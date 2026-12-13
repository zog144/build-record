"""Schema-only portability proof; not an importer, transfer or authority test."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from zog.build_record import Store, canonical, make_record, record_id, inspect, verify_artifacts
from zog.build_record.model import artifact_references, references


def digest(raw):
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def produce(store, host, project, generation, *, predecessor=None):
    blobs = {}
    ids = {}
    def asset(name, raw):
        key = digest(raw)
        blobs[key] = raw
        return dict(name=name, digest=key, size=len(raw))
    def put(label, kind, data, gaps=None):
        ids[label] = store.put(make_record(kind, data, gaps=gaps))
        return ids[label]
    def owner(package):
        return json.dumps([host, project, "fixture-attempt", package], separators=(",", ":"))
    archive = asset("source.tar", b"synthetic source " + host.encode())
    pin = asset("commit-pin.py", b"synthetic pin " + host.encode())
    selection = put("source", "source-selection", dict(package="demo",
        pin=dict(month="2026-12-01", repository="fixture:catalogue",
                 revision="1"*40, path="pins/2026-12-01/commit-pin.py", digest=pin["digest"]),
        upstream=[dict(repository="fixture:upstream", revision="2"*40)], archives=[archive]))
    materials = [asset("compiler-manifest.json", canonical({"fixture": host, "generation": generation}))]
    options = {}
    if predecessor is not None:
        # Illustrative owner receipt material; no claim of real authentication.
        materials.append(asset("compiler-adoption.json", canonical(predecessor)))
        options["adopted_generation_record"] = predecessor["origin"]["record"]
        options["adoption_receipt_digest"] = materials[-1]["digest"]
    package_inputs = put("inputs", "build-inputs", dict(package="demo", step="final",
        purpose="package", sources=[selection], recipe=asset("recipe.json", b"fixture recipe"),
        patches=[], target="x86_64-linux", options=options, environment={"LC_ALL":"C"},
        materials=materials, dependencies=[]))
    start = put("start", "attempt-start", dict(attempt_id=owner("demo"), inputs=package_inputs,
        prepared_at="2026-12-13T12:00:00Z", retry_of=None))
    output = put("output", "package-output", dict(package="demo", attempt=start,
        artifacts=[asset("package-output-inventory.json", b'[]')]))
    result = put("result", "attempt-result", dict(attempt=start, outcome="succeeded",
        finished_at="2026-12-13T12:01:00Z", jobs=[], traces=[], outputs=[output],
        summary="Synthetic package fixture"))
    bindings = [dict(output=output, result=result)]
    assembly_options = dict(options)
    development = predecessor is not None
    if development:
        assembly_options.update(integrity_policy="development", artifact_format="development-rootfs-inventory-v1")
    assembly_inputs = put("assembly_inputs", "build-inputs", dict(package="@rootfs-assembly",
        step="assemble", purpose="assembly", sources=[],
        recipe=asset("assembly-recipe.json", b"fixture assembly recipe"),
        patches=[], target="x86_64-linux", options=assembly_options,
        environment={}, materials=materials, dependencies=bindings))
    assembly_start = put("assembly_start", "attempt-start", dict(attempt_id=owner("@rootfs-assembly"),
        inputs=assembly_inputs, prepared_at="2026-12-13T12:02:00Z", retry_of=None))
    if development:
        inventory = asset("development-rootfs-inventory.json", b'{"entries":[]}')
        outputs = [inventory]
    else:
        root_archive = asset("rootfs.tar", b"synthetic historical archive")
        content = asset("rootfs-content.json", b'{"entries":[]}')
        outputs = [root_archive, content]
    assembly_output = put("assembly_output", "package-output", dict(package="@rootfs-assembly",
        attempt=assembly_start, artifacts=outputs))
    assembly_result = put("assembly_result", "attempt-result", dict(attempt=assembly_start,
        outcome="succeeded", finished_at="2026-12-13T12:03:00Z", jobs=[], traces=[],
        outputs=[assembly_output], summary="Synthetic assembly fixture"))
    data = dict(generation_id=json.dumps([host,project,generation], separators=(",", ":")),
                assembly_result=assembly_result, packages=bindings)
    if development:
        data.update(integrity_policy="development", inventory=inventory)
        root = put("generation", "development-generation", data,
                   ["Fixture development filesystem contents not verified"])
    else:
        data.update(artifact=root_archive, content_manifest=content, verification=[])
        root = put("generation", "generation", data)
    return root, blobs, ids


class PortableGenerationProof(unittest.TestCase):
    def test_original_and_new_destination_roots_are_distinct_and_linked_by_material(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            old_store = Store(base/"origin")
            old_root, old_blobs, old_ids = produce(old_store, "origin-host", "origin-project", "old")
            original = old_store.bundle([old_root])
            dest = Store(base/"destination")
            for key, record in original["records"].items():
                self.assertEqual(dest.put(record), key)
            omitted = {
                original["records"][old_root]["data"]["artifact"]["digest"],
                original["records"][old_ids["source"]]["data"]["archives"][0]["digest"],
            }
            receipt = dict(contract="fixture-adoption-example-not-authority",
                origin=dict(host="origin-host", project="origin-project", generation="old", record=old_root),
                destination=dict(host="new-host", project="new-project"),
                original_record_set=digest(canonical(sorted(original["records"]))),
                omitted_archive_digests=sorted(omitted))
            new_root, new_blobs, new_ids = produce(dest, "new-host", "new-project", "new", predecessor=receipt)
            reopened = Store(base/"destination")
            local = reopened.bundle([new_root])
            lineage = reopened.bundle([new_root, old_root])
            self.assertNotIn(old_root, local["records"])
            self.assertEqual(reopened.bundle([old_root]), original)
            self.assertEqual(set(lineage["records"]), set(local["records"]) | set(original["records"]))
            self.assertTrue(inspect(lineage)["reference_closure_complete"])
            self.assertFalse(inspect(lineage)["declared_gap_free"])
            for key, row in original["records"].items():
                self.assertEqual(record_id(row), key)
                self.assertEqual(lineage["records"][key], row)
            for key, row in local["records"].items():
                if row["kind"] == "attempt-start":
                    self.assertEqual(json.loads(row["data"]["attempt_id"])[:2], ["new-host","new-project"])
            receipt_digest = digest(canonical(receipt))
            for label in ("inputs", "assembly_inputs"):
                row = local["records"][new_ids[label]]
                self.assertEqual(row["data"]["options"]["adopted_generation_record"], old_root)
                self.assertIn(receipt_digest, {a["digest"] for a in row["data"]["materials"]})
                self.assertNotIn(old_root, {key for key, _ in references(row)})
            paths = {}
            for key, raw in {**old_blobs, **new_blobs}.items():
                if key not in omitted:
                    path = base/key[7:]
                    path.write_bytes(raw)
                    paths[key] = path
            report = verify_artifacts(lineage, paths)
            self.assertEqual({x["digest"] for x in report["artifact_verification"]
                              if x["status"]=="not-provided"}, omitted)
            self.assertTrue(all(x["status"]=="verified" for x in report["artifact_verification"]
                                if x["digest"] not in omitted))
            self.assertFalse(report["subjects"][0]["filesystem_contents_verified"])
            self.assertEqual(report["subjects"][1]["kind"], "generation")
