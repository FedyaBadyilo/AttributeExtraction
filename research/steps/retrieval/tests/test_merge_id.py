from research.steps.retrieval.domain.merge.context_merge import compute_merged_chunk_id


def test_compute_merged_chunk_id_is_order_invariant() -> None:
    ids_a = [2, 1, 3]
    ids_b = [3, 2, 1]
    assert compute_merged_chunk_id(ids_a) == compute_merged_chunk_id(ids_b)


def test_compute_merged_chunk_id_deduplicates() -> None:
    assert compute_merged_chunk_id([1, 1, 2]) == compute_merged_chunk_id([2, 1])


def test_compute_merged_chunk_id_differs_for_different_sets() -> None:
    assert compute_merged_chunk_id([1]) != compute_merged_chunk_id([2])
