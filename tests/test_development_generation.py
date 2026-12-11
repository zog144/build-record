"""Development provenance is not an archived or verified full generation."""
import tempfile
import unittest
from zog.build_record import make_record, Store, inspect, audit_generation
from zog.build_record.model import RecordError, artifact_references

class DevelopmentGenerationTests(unittest.TestCase):
    def test_development_record_is_explicit_and_not_full_audit(self):
        for policy in ("development", "development-final-sha256"):
            with self.subTest(policy=policy), tempfile.TemporaryDirectory() as folder:
                asset={"name":"development-rootfs-inventory.json","digest":"sha256:"+"a"*64,"size":10}
                record=make_record("development-generation",dict(generation_id="test",
                    assembly_result="sha256:"+"b"*64,packages=[dict(output="sha256:"+"c"*64,result=None)],
                    integrity_policy=policy,inventory=asset),gaps=["Rootfs content verification deferred in development."])
                store=Store(folder)
                key=store.put(record)
                self.assertEqual(store.get(key),record)
                self.assertEqual(artifact_references(record),[asset])
                bundle=dict(schema_version=1,roots=[key],records={key:record})
                report=inspect(bundle)
                self.assertEqual(report["subjects"][0]["integrity_policy"],policy)
                self.assertIs(report["subjects"][0]["filesystem_contents_verified"],False)
                with self.assertRaisesRegex(RecordError,"audit root must be a generation"):
                    audit_generation(bundle,dict(schema_version=1,record=key,generation_id="test",packages=[]))
                with self.assertRaises(RecordError):
                    make_record("development-generation",record["data"])
                with self.assertRaises(RecordError):
                    make_record("development-generation",dict(record["data"],artifact=asset),gaps=record["gaps"])
