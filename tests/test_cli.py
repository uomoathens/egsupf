from egsupf.cli import main


def test_info(capsys):
    assert main(["info"]) == 0
    out = capsys.readouterr().out
    assert "Equity-Aware Graph Spatio-Demographic Urban Planning Framework" in out
    assert "Layer 7" in out


def test_cite(capsys):
    assert main(["cite"]) == 0
    assert "City of the Future" in capsys.readouterr().out
