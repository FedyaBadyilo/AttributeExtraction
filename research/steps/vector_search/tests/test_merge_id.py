from research.steps.vector_search.domain.merge.context_merge import compute_merged_chunk_id


def test_compute_merged_chunk_id_is_order_invariant() -> None:
    ids_a = ["b", "a", "c"]
    ids_b = ["c", "b", "a"]
    assert compute_merged_chunk_id(ids_a) == compute_merged_chunk_id(ids_b)


def test_compute_merged_chunk_id_deduplicates() -> None:
    assert compute_merged_chunk_id(["a", "a", "b"]) == compute_merged_chunk_id(["b", "a"])


def test_compute_merged_chunk_id_differs_for_different_sets() -> None:
    assert compute_merged_chunk_id(["a"]) != compute_merged_chunk_id(["b"])
