import pytest

from aegis.services.note_titles import note_title


@pytest.mark.parametrize("text,category,expected", [
    (
        "I ate sambar today",
        "General",
        "Sambar Meal",
    ),
    (
        "I have an interview on January 4th 2027",
        "Interviews",
        "Upcoming Interview",
    ),
    (
        "I have an interview with Google tomorrow",
        "Interviews",
        "Google Interview",
    ),
    (
        "I applied for a software engineer position at Google",
        "Applications",
        "Google Application",
    ),
    (
        "I need to prepare for my Amazon interview",
        "Interviews",
        "Amazon Interview Preparation",
    ),
    (
        "I got rejected by Microsoft today",
        "Rejections",
        "Microsoft Rejection",
    ),
    (
        "I need to pay my electricity bill tomorrow",
        "Tasks",
        "Electricity Bill Payment",
    ),
    (
        "I went to the gym this morning",
        "Personal",
        "Morning Workout",
    ),
    (
        "My friend is coming over for dinner tomorrow",
        "Personal",
        "Dinner Plans",
    ),
    (
        "I need to renew my passport",
        "Tasks",
        "Passport Renewal",
    ),
])
def test_semantic_titles(text, category, expected):
    assert note_title(text, category) == expected


@pytest.mark.parametrize("text", [
    "",
    "I",
    "I need to finish the report for work tomorrow",
    "Some very long unfamiliar personal note",
    "January 4th 2027",
    "I have an interview with Example Company tomorrow",
])
def test_title_word_limit(text):
    title = note_title(text)

    assert title.strip()
    assert len(title.split()) <= 3
