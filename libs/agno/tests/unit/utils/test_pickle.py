import warnings
from pathlib import Path

from agno.utils.pickle import pickle_object_to_file, unpickle_object_from_file


def test_pickle_roundtrip_closes_files_without_resource_warning(tmp_path: Path):
    target = tmp_path / "nested" / "obj.pkl"
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", ResourceWarning)
        pickle_object_to_file({"a": 1}, target)
        loaded = unpickle_object_from_file(target, verify_class=dict)
    assert loaded == {"a": 1}
    assert not [w for w in caught if issubclass(w.category, ResourceWarning)]
