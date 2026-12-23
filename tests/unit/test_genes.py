"""``gene_info`` and ``lookup_terms``."""

from conftest import bound_value, echo_gene_lookup, known_genes

from radiant_mcp import sql as _sql
from radiant_mcp.services.genes import resolve_genes
from radiant_mcp.tools.genes import gene_info, lookup_terms


def test_gene_info(fake_api, fake_sql, run):
    echo_gene_lookup(fake_sql)
    fake_sql.on("omim_gene_panel", [{"condition_name": "Dravet", "inheritance_code": '["AD"]'}])
    fake_sql.on("hpo_gene_panel", [{"hpo_term_id": f"HP:{i:07d}"} for i in range(150)])
    fake_sql.on("gene_panel_mv", _sql.SqlError("Unknown table gene_panel_mv"))
    fake_sql.on("gnomad_constraint", [{"transcript_id": "ENST1", "pli": 1.0, "loeuf": 0.1}])

    result = run(gene_info("scn1a", tenant="demo"))

    assert result["data"]["symbol"] == "SCN1A" and result["data"]["ensembl_gene_id"] == "ENSG1"
    assert result["data"]["omim_conditions"] == [{"condition_name": "Dravet", "inheritance_code": ["AD"]}]
    assert result["data"]["hpo_terms_count"] == 150 and len(result["data"]["hpo_terms"]) == 100
    assert result["data"]["gnomad_constraint"][0]["pli"] == 1.0
    assert "tenant_gene_panels" not in result["data"]
    assert result["warnings"] == ["tenant_panels: StarRocks error: Unknown table gene_panel_mv"]
    [(sql, values)] = fake_sql.matching("ensembl_exon_by_gene")
    assert bound_value(sql, values, "e.gene_id = ") == "ENSG1"


def test_gene_info_unknown_gene(fake_api, fake_sql, run):
    known_genes(fake_sql)
    error = run(gene_info("NOPE1", tenant="demo"))["error"]
    # The lookup does not read aliases: the agent is told to retry with the HGNC symbol.
    assert error["code"] == "not_found" and "official HGNC symbol" in error["message"]
    assert "aliases, and previous symbols shared by several genes, are not resolved" in error["message"]


def test_lookup_terms(fake_api, run):
    fake_api.on("mondo", "mondo_term_auto_complete", [
        {"highlight": {"id": "x"}, "source": {"id": "MONDO:0100135", "name": "Dravet syndrome"}},
        {"source": {}},
    ])
    result = run(lookup_terms("mondo", " dravet ", tenant="demo", limit=500))
    assert result["data"]["terms"] == [{"id": "MONDO:0100135", "name": "Dravet syndrome"}]
    # One past the cap of 50, to tell a cut list.
    assert fake_api.kwargs("mondo_term_auto_complete") == {"tenant": "demo", "prefix": "dravet", "limit": "51"}
    assert result.get("truncated") is None


def test_lookup_terms_says_when_it_cut_the_list(fake_api, run):
    fake_api.on("hpo", "hpo_term_auto_complete", [{"source": {"id": f"HP:{i:07d}", "name": "x"}} for i in range(3)])
    result = run(lookup_terms("hpo", "seiz", tenant="demo", limit=2))
    assert len(result["data"]["terms"]) == 2 and "raise `limit`" in result["truncated"]["reason"]


def test_lookup_terms_validates(fake_api, run):
    assert "Unknown ontology" in run(lookup_terms("go", "x"))["error"]["message"]
    assert "non-empty" in run(lookup_terms("hpo", "  "))["error"]["message"]


def test_gene_info_says_which_lists_it_cut(fake_api, fake_sql, run):
    # OMIM, Orphanet and constraint are read one row past their limit: a cut list says so.
    echo_gene_lookup(fake_sql)
    fake_sql.on("omim_gene_panel", [{"condition_name": f"c{i}", "inheritance_code": "[]"} for i in range(51)])
    fake_sql.on("orphanet_gene_panel", [{"disorder": "d", "inheritance_code": "[]"}])
    fake_sql.on("gnomad_constraint", [{"transcript_id": f"ENST{i}", "pli": 1.0} for i in range(11)])
    result = run(gene_info("SCN1A", tenant="demo"))
    assert len(result["data"]["omim_conditions"]) == 50 and len(result["data"]["gnomad_constraint"]) == 10
    assert sorted(result["truncated"]["lists"]) == ["gnomad_constraint", "omim_conditions"]


def test_an_expired_token_fails_gene_info_instead_of_warning_on_every_section(fake_api, fake_sql, run):
    echo_gene_lookup(fake_sql)
    fake_sql.on("omim_gene_panel", _sql.SqlError("Authentication expired", "expired"))
    result = run(gene_info("SCN1A", tenant="demo"))
    assert result["ok"] is False and result["error"]["code"] == "auth_required"


def test_genes_resolve_in_one_query_whatever_the_case(fake_sql):
    known_genes(fake_sql, "TP53", {"name": "C1ORF112", "symbol": "FIRRM", "hgnc_id": "HGNC:25565", "ensembl_gene_id": "ENSG00000000460"})
    found = resolve_genes("jwt", ["tp53", "C1orf112", "P53"])
    assert {name: g and g.symbol for name, g in found.items()} == {"tp53": "TP53", "C1orf112": "FIRRM", "P53": None}
    assert len(fake_sql.gene_lookups) == 1


def test_the_best_match_of_a_name_wins_but_keeps_the_ensembl_id_asked_for(fake_sql):
    gene = {"symbol": "GENE1", "hgnc_id": "HGNC:1"}
    known_genes(fake_sql,
                {"name": "GENE1", **gene, "ensembl_gene_id": "ENSG1"},
                {"name": "GENE1", "symbol": "OTHER", "hgnc_id": "HGNC:2", "ensembl_gene_id": "ENSG9"},
                {"name": "ENSG2", **gene, "ensembl_gene_id": "ENSG1"},
                {"name": "ENSG2", **gene, "ensembl_gene_id": "ENSG2"})
    found = resolve_genes("jwt", ["GENE1", "ENSG2"])
    assert found["GENE1"].hgnc_id == "HGNC:1" and found["ENSG2"].ensembl_gene_id == "ENSG2"


def test_gene_info_of_a_renamed_gene(fake_api, fake_sql, run):
    known_genes(fake_sql, {"name": "C1ORF112", "symbol": "FIRRM", "hgnc_id": "HGNC:25565", "ensembl_gene_id": "ENSG00000000460"})
    # OMIM holds the condition under the symbol and under an alias.
    fake_sql.on("omim_gene_panel", [{"condition_name": "c", "inheritance_code": '["AR"]'}] * 2)
    data = run(gene_info("C1orf112", tenant="demo"))["data"]
    assert (data["symbol"], data["hgnc_id"]) == ("FIRRM", "HGNC:25565")
    assert len(data["omim_conditions"]) == 1
    panels = fake_sql.matching("panel")
    assert len(panels) == 6
    for sql, values in panels:
        assert "HGNC:25565" in values.values() and "FIRRM" not in values.values(), sql


def test_gene_info_gives_each_tenant_panel_its_code_and_name(fake_api, fake_sql, run):
    # The occurrence tools filter tenant_gene_panel on the code: the name alone would match nothing.
    echo_gene_lookup(fake_sql)
    fake_sql.on("gene_panel_mv", [{"code": "EPILEP", "name": "Epilepsy"}])
    result = run(gene_info("SCN1A", tenant="demo"))
    assert result["data"]["tenant_gene_panels"] == [{"code": "EPILEP", "name": "Epilepsy"}]
