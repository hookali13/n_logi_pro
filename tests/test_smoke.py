import n_logi_pro


def test_package_import():
    """Test simple d'import du package."""
    assert n_logi_pro is not None


def test_version_attribute():
    """Vérifie que l'attribut __version__ existe."""
    assert hasattr(n_logi_pro, "__version__")
