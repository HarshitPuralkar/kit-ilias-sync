import pytest

from ilias_sync.config import ConfigError, load, parse, set_course_id


def test_minimal():
    cfg = parse({"root": "~/KIT", "username": "uabcd", "course": [{"name": "Robotics I", "id": 123}]})
    assert cfg.courses[0].crawler_name == "robotics-i"
    assert cfg.schedule.times == ["07:40", "13:20", "20:50"]
    assert "vorlesung" in cfg.courses[0].lecture_keywords


@pytest.mark.parametrize(
    "data",
    [
        {"username": "u", "course": [{"name": "A"}]},
        {"root": "/x", "course": [{"name": "A"}]},
        {"root": "/x", "username": "u", "course": []},
        {"root": "/x", "username": "u", "course": [{"name": "A"}, {"name": "a"}]},
        {"root": "/x", "username": "u", "course": [{"name": "A/B"}]},
        {"root": "/x", "username": "u", "course": [{"name": "A", "id": -1}]},
        {"root": "/x", "username": "u", "schedule": {"times": ["25:00"]}, "course": [{"name": "A"}]},
    ],
)
def test_invalid(data):
    with pytest.raises(ConfigError):
        parse(data)


def test_set_course_id_keeps_comments(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text(
        'root = "/x"\nusername = "u"\n\n# my courses\n[[course]]\nname = "Algorithms II"\n'
        'title = "Algorithmen II"\n\n[[course]]\nname = "Robotics I"\nid = 1\n',
        encoding="utf-8",
    )
    set_course_id(p, "Algorithms II", 4242)
    set_course_id(p, "Robotics I", 7)
    cfg = load(p)
    assert [c.id for c in cfg.courses] == [4242, 7]
    assert "# my courses" in p.read_text()


def test_example_config_parses():
    from pathlib import Path

    cfg = load(Path(__file__).parent.parent / "config.example.toml")
    assert len(cfg.courses) == 7
