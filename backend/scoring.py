WEIGHTS = {
    "source_credibility": 0.30,
    "evidence_strength": 0.25,
    "logical_consistency": 0.20,
    "verifiability": 0.15,
    "information_recency": 0.10
}


def calculate_score(
    source_credibility,
    evidence_strength,
    logical_consistency,
    verifiability,
    information_recency
):
    weights = dict(WEIGHTS)

    values = {
        "source_credibility": source_credibility,
        "evidence_strength": evidence_strength,
        "logical_consistency": logical_consistency,
        "verifiability": verifiability,
        "information_recency": information_recency
    }

    for name, value in values.items():

        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{name} doit être un nombre.")

        if not 0 <= value <= 100:
            raise ValueError(
                f"{name} doit être compris entre 0 et 100."
            )

    score = sum(
        values[name] * weights[name]
        for name in weights
    )

    return {
        "score": round(score, 2),
        "indicators": values,
        "weights": weights
    }