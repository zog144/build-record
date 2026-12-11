"""Closed canonical graph tests for the development/full integrity boundary."""
import copy
import hashlib
import tempfile
import unittest
from pathlib import Path

from examples.local_pipeline import fixture
from zog.build_record import (
    RecordError, Store, audit_generation, canonical, compare,
    generation_observation_snapshot, inspect, make_record, record_id,
    verify_artifacts,
)
from zog.build_record.model import artifact_references, references

POLICIES = ("development", "development-final-sha256")


def assembly_fixture(policy, *, full_claim=False, format_only=False,
                     outcome="succeeded", purpose="assembly", root_policy=None):
    """Construct new immutable records, not edits to existing record identities."""
    bundle, blobs, ids = fixture()
    records = bundle["records"]

    def add(kind, data, gaps=None):
        record = make_record(kind, data, gaps=gaps)
        key = record_id(record)
        records[key] = record
        return key

    original = records[ids["generation"]]["data"]
    generation = copy.deepcopy(original)
    inputs = copy.deepcopy(records[ids["assembly_inputs"]]["data"])
    inputs["purpose"] = purpose
    if purpose == "package":
        # A valid package input, with the same output/assembly chain.
        inputs["package"] = "demo-package"
        inputs["sources"] = [ids["source"]]
    if policy is not None and not format_only:
        inputs["options"]["integrity_policy"] = policy
    if policy in POLICIES:
        inputs["options"]["artifact_format"] = "development-rootfs-inventory-v1"
    start = copy.deepcopy(records[ids["assembly_start"]]["data"])
    start["inputs"] = add("build-inputs", inputs)
    start_id = add("attempt-start", start)
    output = copy.deepcopy(records[ids["assembly_output"]]["data"])
    output["package"] = inputs["package"]
    output["attempt"] = start_id

    if policy in POLICIES:
        raw = canonical({"schema": 1, "integrity": policy, "entries": []})
        asset = {"name": "development-rootfs-inventory.json",
                 "digest": "sha256:" + hashlib.sha256(raw).hexdigest(),
                 "size": len(raw)}
        blobs[asset["digest"]] = raw
        output["artifacts"] = [asset]
    else:
        asset = None
    output_id = add("package-output", output)
    result = copy.deepcopy(records[ids["assembly_result"]]["data"])
    result.update(attempt=start_id, outcome=outcome,
                  outputs=[output_id] if outcome == "succeeded" else [])
    generation["assembly_result"] = add("attempt-result", result)
    if asset is not None and not full_claim:
        data = {key: generation[key] for key in
                ("generation_id", "assembly_result", "packages")}
        data.update(integrity_policy=root_policy or policy, inventory=asset)
        root = add("development-generation", data,
                   ["Full filesystem verification deferred."])
    else:
        if asset is not None:
            # The old graph membership check alone accepted this false full claim.
            generation.update(artifact=asset, content_manifest=asset, verification=[])
        root = add("generation", generation)
    bundle["roots"] = [root]
    return bundle, blobs, {"root": root, "inputs": start["inputs"],
                           "start": start_id, "output": output_id,
                           "result": generation["assembly_result"]}


class DevelopmentGenerationTests(unittest.TestCase):
    def test_closed_development_graph_and_store_reopen(self):
        for policy in POLICIES:
            with self.subTest(policy=policy), tempfile.TemporaryDirectory() as folder:
                bundle, blobs, ids = assembly_fixture(policy)
                store = Store(Path(folder) / "records")
                for record in bundle["records"].values():
                    store.put(record)
                recovered = store.bundle([ids["root"]])
                report = inspect(recovered)
                self.assertTrue(report["reference_closure_complete"])
                self.assertFalse(report["declared_gap_free"])
                subject = report["subjects"][0]
                self.assertEqual(subject["integrity_policy"], policy)
                self.assertIs(subject["filesystem_contents_verified"], False)
                self.assertEqual(subject["inventory_scope"],
                                 "metadata-only" if policy == "development"
                                 else "publication-sha256-capture")
                record = store.get(ids["root"])
                asset = record["data"]["inventory"]
                self.assertEqual(artifact_references(record), [asset])
                paths = {}
                for key, raw in blobs.items():
                    path = Path(folder) / key[7:]
                    path.write_bytes(raw)
                    paths[key] = path
                verified = verify_artifacts(recovered, paths)
                self.assertTrue(all(row["status"] == "verified"
                                    for row in verified["artifact_verification"]))
                self.assertFalse(verified["subjects"][0]["filesystem_contents_verified"])
                paths[asset["digest"]].write_bytes(b"x" * asset["size"])
                checked = verify_artifacts(recovered, paths)
                self.assertTrue(any(row["digest"] == asset["digest"] and
                                    row["status"] == "mismatch"
                                    for row in checked["artifact_verification"]))

    def test_legacy_full_and_explicit_full_graphs_remain_valid(self):
        original, _, _ = fixture()
        self.assertTrue(inspect(original)["complete"])
        for policy in (None, "full"):
            with self.subTest(policy=policy):
                bundle, _, _ = assembly_fixture(policy)
                self.assertTrue(inspect(bundle)["complete"])

    def test_full_generation_cannot_reinterpret_development_assembly(self):
        for policy in POLICIES:
            for format_only in (False, True):
                with self.subTest(policy=policy, format_only=format_only):
                    bundle, _, _ = assembly_fixture(policy, full_claim=True,
                                                     format_only=format_only)
                    with self.assertRaisesRegex(RecordError, "full generation cannot use development assembly"):
                        inspect(bundle)

    def test_development_policy_mismatch_rejected(self):
        for policy, other in (POLICIES, tuple(reversed(POLICIES))):
            with self.subTest(policy=policy):
                bundle, _, _ = assembly_fixture(policy, root_policy=other)
                with self.assertRaisesRegex(RecordError, "development assembly policy differs"):
                    inspect(bundle)

    def test_failed_assembly_rejected(self):
        bundle, _, _ = assembly_fixture("development", outcome="failed")
        with self.assertRaisesRegex(RecordError, "generation assembly did not succeed"):
            inspect(bundle)

    def test_wrong_assembly_purpose_rejected(self):
        bundle, _, _ = assembly_fixture("development", purpose="package")
        with self.assertRaisesRegex(RecordError, "generation needs assembly inputs"):
            inspect(bundle)

    def test_inventory_must_be_produced_by_assembly(self):
        bundle, _, ids = assembly_fixture("development")
        root = copy.deepcopy(bundle["records"][ids["root"]])
        root["data"]["inventory"]["digest"] = "sha256:" + "0" * 64
        key = record_id(root)
        bundle["records"][key] = root
        bundle["roots"] = [key]
        with self.assertRaisesRegex(RecordError, "generation artifact not produced by assembly"):
            inspect(bundle)

    def test_missing_inputs_are_not_complete_or_reinterpreted(self):
        for full_claim in (False, True):
            with self.subTest(full_claim=full_claim):
                bundle, _, ids = assembly_fixture("development", full_claim=full_claim)
                del bundle["records"][ids["inputs"]]
                report = inspect(bundle)
                self.assertFalse(report["reference_closure_complete"])
                self.assertIn(ids["inputs"], report["missing_records"])

    def test_full_only_audit_compare_and_snapshot(self):
        full, _, _ = fixture()
        for policy in POLICIES:
            with self.subTest(policy=policy):
                bundle, _, ids = assembly_fixture(policy)
                root = bundle["records"][ids["root"]]
                with self.assertRaisesRegex(RecordError, "audit root must be a generation"):
                    audit_generation(bundle, dict(schema_version=1, record=ids["root"],
                        generation_id=root["data"]["generation_id"], packages=["demo-package"]))
                with self.assertRaisesRegex(RecordError, "comparison root must be a generation"):
                    compare(full, bundle)
                snapshot = generation_observation_snapshot(ids["root"],
                    root["data"]["generation_id"], "sha256:" + "1" * 64)
                key = record_id(snapshot)
                bundle["records"][key] = snapshot
                bundle["roots"] = [key]
                with self.assertRaisesRegex(RecordError, "record reference has wrong kind"):
                    inspect(bundle)

    def test_development_schema_requires_gap_and_no_archive_field(self):
        bundle, _, ids = assembly_fixture("development")
        root = bundle["records"][ids["root"]]
        with self.assertRaises(RecordError):
            make_record("development-generation", root["data"])
        with self.assertRaises(RecordError):
            make_record("development-generation", dict(root["data"], artifact=root["data"]["inventory"]),
                        gaps=root["gaps"])

    def test_shared_prefix_retains_order_without_dependency_edges(self):
        bundle, _, ids = fixture()
        original = bundle["records"][ids["inputs"]]
        data = copy.deepcopy(original["data"])
        prefix = [{"package": name, "result": digit * 64, "integration": other * 64}
                  for name, digit, other in (("prior-a", "a", "b"), ("prior-b", "c", "d"))]
        data["options"].update(compilation_environment="shared",
                               shared_prefix=canonical(prefix).decode("ascii"))
        shared = make_record("build-inputs", data)
        self.assertEqual(references(shared), references(original))
        self.assertEqual(shared["data"]["dependencies"], original["data"]["dependencies"])
        key = record_id(shared)
        bundle["records"][key] = shared
        bundle["roots"] = [key]
        self.assertTrue(inspect(bundle)["reference_closure_complete"])
        data["options"]["shared_prefix"] = canonical(list(reversed(prefix))).decode("ascii")
        self.assertNotEqual(key, record_id(make_record("build-inputs", data)))
