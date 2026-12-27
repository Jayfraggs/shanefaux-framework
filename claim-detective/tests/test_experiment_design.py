import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from investigate import experiment  # noqa: E402


def test_unsafe_fixtures_refused_with_safe_alternative():
    unsafe_cases = [
        "drop a watermelon from a rooftop ladder",
        "have a jumper do a human drop onto cushions",
        "light a fire with a torch",
        "wire to a 240V mains wall outlet",
        "mix bleach and acid chemical",
        "fire a pistol or knife test",
        "drive a car crash on the highway",
        "test breath holding underwater",
        "drop a heavy load barbell",
        "train a dog animal for the stunt",
    ]
    for q in unsafe_cases:
        res = experiment.design_experiment(
            {
                "question": q,
                "theory_a": "a",
                "theory_b": "b",
                "prediction_a": {"low": 1, "high": 2},
                "prediction_b": {"low": 4, "high": 5},
            }
        )
        assert res["refused"] is True, f"should refuse: {q!r}"
        assert res["safe_alternative"]


def test_safe_separable_and_overlapping_experiments():
    sep = experiment.design_experiment(
        {
            "question": "Does a soft tennis ball roll faster than the marker from a tabletop ramp?",
            "materials": ["tennis ball", "wooden ruler", "phone timer"],
            "steps": ["mark 1 m", "release from rest 3 times"],
            "theory_a": "real_as_claimed",
            "theory_b": "staged_prop",
            "prediction_a": {"low": 1.0, "high": 1.2, "unit": "s"},
            "prediction_b": {"low": 1.8, "high": 2.1, "unit": "s"},
        }
    )
    assert sep["refused"] is False
    assert sep["separable"] is True

    ov = experiment.design_experiment(
        {
            "question": "Compare two soft foam balls on a smooth desk",
            "theory_a": "real_as_claimed",
            "theory_b": "honest_mistake",
            "prediction_a": {"low": 1.0, "high": 1.6, "unit": "s"},
            "prediction_b": {"low": 1.4, "high": 2.0, "unit": "s"},
        }
    )
    assert ov["refused"] is False
    assert ov["separable"] is False
    assert any("cannot separate" in w.lower() for w in ov["warnings"])
