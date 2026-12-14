from cogs.weather import _strip_accents, _state_to_uf


def test_strip_accents():
    assert _strip_accents("São Paulo") == "Sao Paulo"
    assert _strip_accents("Ceará") == "Ceara"
    assert _strip_accents("Brasilia") == "Brasilia"


def test_state_to_uf_known_state():
    assert _state_to_uf("Parana") == "PR"
    assert _state_to_uf("Paraná") == "PR"
    assert _state_to_uf("sao paulo") == "SP"


def test_state_to_uf_unknown_state():
    assert _state_to_uf("Nao E Um Estado") is None


def test_previsao_diaria_vai_pro_modelo_com_chance_de_chuva():
    """consultar_clima prometia previsao e so mandava o clima de agora."""
    from cogs.weather import previsao_diaria

    forecast = {"daily": {
        "time": ["2026-12-14", "2026-12-15"],
        "weather_code": [61, 0],
        "temperature_2m_min": [16.1, 18.0],
        "temperature_2m_max": [26.8, 29.5],
        "precipitation_probability_max": [92, 5],
    }}
    dias = previsao_diaria(forecast)
    assert [d["data"] for d in dias] == ["2026-12-14", "2026-12-15"]
    assert dias[0]["chance_chuva_pct"] == 92 and dias[0]["max_c"] == 26.8
    assert previsao_diaria({}) == []
