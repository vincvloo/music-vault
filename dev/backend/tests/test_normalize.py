import pytest

from vault.normalize import (
    canonical_key,
    channel_artist,
    clean,
    clean_title,
    is_music_channel,
    slugify,
    split_artist_title,
)


@pytest.mark.parametrize(
    "raw, display, variant",
    [
        ("Weird Fishes/Arpeggi", "Weird Fishes/Arpeggi", None),
        ("Creep (Official Music Video)", "Creep", None),
        ("Creep [Official Video] [4K]", "Creep", None),
        ("Bohemian Rhapsody - Remastered 2011", "Bohemian Rhapsody", None),
        ("Bohemian Rhapsody - 2011 Remaster", "Bohemian Rhapsody", None),
        ("Creep (Live at Glastonbury)", "Creep (Live at Glastonbury)", "live"),
        ("One More Time - Radio Edit", "One More Time - Radio Edit", "edit"),
        ("Love Story (Taylor's Version)", "Love Story (Taylor's Version)", None),
        ("(Don't Fear) The Reaper", "(Don't Fear) The Reaper", None),
        ("Get Lucky (feat. Pharrell Williams)", "Get Lucky", None),
        ("Song (Lyrics)", "Song", None),
    ],
)
def test_clean_title(raw, display, variant):
    d, _, v = clean_title(raw)
    assert d == display
    assert v == variant


def test_variant_is_part_of_key():
    studio = clean("Radiohead", "Creep")
    live = clean("Radiohead", "Creep (Live)")
    assert studio.canonical_key == "radiohead::creep"
    assert live.canonical_key == "radiohead::creep__live"


def test_key_ignores_case_accents_and_the():
    assert clean("The Beatles", "Hey Jude").canonical_key == clean("Beatles", "HEY JUDE").canonical_key
    assert clean("Beyoncé", "Halo").canonical_key == "beyonce::halo"
    assert canonical_key("Simon & Garfunkel", "Mrs. Robinson") == "simon_and_garfunkel::mrs_robinson"


def test_artist_feat_removed():
    assert clean("Daft Punk feat. Pharrell Williams", "Get Lucky").artist == "Daft Punk"
    assert clean("Simon & Garfunkel", "x").artist == "Simon & Garfunkel"


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Radiohead - Creep", ("Radiohead", "Creep")),
        ("Radiohead – Creep (Official Video)", ("Radiohead", "Creep (Official Video)")),
        ("Queen - Bohemian Rhapsody - Remastered", ("Queen", "Bohemian Rhapsody - Remastered")),
        ("JustATitle", None),
    ],
)
def test_split(text, expected):
    assert split_artist_title(text) == expected


def test_split_by():
    assert split_artist_title("Creep by Radiohead", allow_by=True) == ("Radiohead", "Creep")


def test_channel():
    assert channel_artist("Radiohead - Topic") == "Radiohead"
    assert channel_artist("RadioheadVEVO") == "Radiohead"
    assert is_music_channel("Radiohead - Topic")
    assert is_music_channel("TaylorSwiftVEVO")
    assert not is_music_channel("Veritasium")


def test_slugify():
    assert slugify("  Hello,  World! ") == "hello_world"
