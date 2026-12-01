from types import SimpleNamespace

import pytest

from checkpoint_destination_budget import _check_reserves


@pytest.mark.parametrize(("free_blocks", "free_inodes", "reason"), [
    (7, 9, "STORAGE_ARCHIVE_DESTINATION_BYTES_INSUFFICIENT"),
    (8, 8, "STORAGE_ARCHIVE_DESTINATION_INODES_INSUFFICIENT"),
    (8, 9, None),
])
def test_restore_budget_counts_allocation_rounding_and_staging_directories(free_blocks, free_inodes, reason):
    fs = SimpleNamespace(f_frsize=4096, f_blocks=1024, f_files=1024, f_bavail=free_blocks, f_favail=free_inodes)
    budget = {"reserve_free_bytes": 3 * 4096, "reserve_free_inodes": 5}
    sizes = (1, 4097)
    if reason:
        with pytest.raises(ValueError, match=reason):
            _check_reserves(fs, budget, sizes, directories=2)
    else:
        _check_reserves(fs, budget, sizes, directories=2)
