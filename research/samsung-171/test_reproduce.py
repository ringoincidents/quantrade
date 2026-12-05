from reproduce import report


def test_actual_flow_and_evidence_gates():
    result = report()["report"]
    assert result["ttm_krw_million"]["operating_income"] == 274_239_351
    assert result["ttm_krw_million"]["cfo_less_cash_acquisition_capex"] == 201_022_467
    assert result["historical_da_krw_million"] == 50_368_955
    assert result["memory_package_output_thousand_1gb_equivalent"]["yoy_pct"] == "22.061534"
    assert set(result["valuation"].values()) == {None}
    assert set(result["accepted_market_inputs"].values()) == {None}
