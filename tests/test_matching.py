from mumbai_local_mcp.matching import rank, similarity


def test_similarity_is_on_a_scale_from_zero_to_one():
    assert similarity("dadar", "dadar") == 1.0
    assert 0.0 <= similarity("dadar", "kalyan") < 1.0


def test_rank_puts_the_best_target_first():
    aliases = {"dadar": "DR", "kalyan": "KYN", "thane": "TNA"}
    ranked = rank("kalyan", aliases)
    scores = [score for _, score in ranked]
    assert scores == sorted(scores, reverse=True)
    assert ranked[0] == ("KYN", 1.0)


def test_rank_gives_one_entry_per_target_with_its_best_score():
    aliases = {"dadar": "DR", "dadar west": "DR", "kalyan": "KYN"}
    ranked = rank("dadar", aliases)
    assert [target for target, _ in ranked].count("DR") == 1
    assert len(ranked) == 2
    assert dict(ranked)["DR"] == 1.0
