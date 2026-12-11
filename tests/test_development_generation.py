"""Development provenance is not an archived or verified full generation."""
import pytest
from zog.build_record import make_record, Store, inspect, audit_generation
from zog.build_record.model import RecordError, artifact_references

@pytest.mark.parametrize("policy", ["development", "development-final-sha256"])
def test_development_record_is_explicit_and_not_full_audit(tmp_path, policy):
    asset={"name":"development-rootfs-inventory.json","digest":"sha256:"+"a"*64,"size":10}
    record=make_record("development-generation",dict(generation_id="test",
        assembly_result="sha256:"+"b"*64,packages=[dict(output="sha256:"+"c"*64,result=None)],
        integrity_policy=policy,inventory=asset),gaps=["Rootfs content verification deferred in development."])
    store=Store(tmp_path)
    key=store.put(record)
    assert store.get(key)==record
    assert artifact_references(record)==[asset]
    bundle=dict(schema_version=1,roots=[key],records={key:record})
    report=inspect(bundle)
    assert report["subjects"][0]["integrity_policy"]==policy
    assert report["subjects"][0]["filesystem_contents_verified"] is False
    with pytest.raises(RecordError,match="audit root must be a generation"):
        audit_generation(bundle,dict(schema_version=1,record=key,generation_id="test",packages=[]))
    with pytest.raises(RecordError):
        make_record("development-generation",record["data"])
    with pytest.raises(RecordError):
        make_record("development-generation",dict(record["data"],artifact=asset),gaps=record["gaps"])
