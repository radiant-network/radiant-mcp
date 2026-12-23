"""SQL of the gene resolution and of ``gene_info``: gene panels and gnomAD constraint."""


from .. import sql as _sql
from ..domain.genes import Gene
from .gene_match import current_symbol_join, in_genes

# Rows shown per list (gene_info says when it cuts one).
LIST_LIMITS = {"omim": 50, "orphanet": 50, "constraint": 10}


def gene_lookup_query(names: list[str]) -> tuple[str, _sql.Params]:
    """The genes that ``names`` (symbols or Ensembl gene ids, any case) can designate: ``name``
    is the matched one, upper-cased. A current symbol comes before a previous one.

    An alias is not a name of the gene. A symbol that several genes had has no row in the
    lookup: it is searched in Ensembl only among the genes without HGNC id.
    """
    p = _sql.Params()
    upper = [name.upper() for name in names]
    shared = _sql.shared_db()
    return (
        "SELECT UPPER(l.id) AS name, l.symbol, l.hgnc_id, g.gene_id AS ensembl_gene_id, l.matched_by"
        f" FROM {shared}.hgnc_gene_lookup l LEFT JOIN {shared}.ensembl_gene g ON g.hgnc_id = l.hgnc_id"
        f" WHERE l.id_type IN ({p.list(('symbol', 'ensembl'))}) AND l.matched_by IN ({p.list(('current', 'previous'))})"
        f" AND UPPER(l.id) IN ({p.list(upper)})"
        " UNION ALL"
        f" SELECT IF(g.gene_id IN ({p.list(upper)}), g.gene_id, UPPER(g.name)) AS name,"
        f" COALESCE(hg.symbol, g.name) AS symbol, g.hgnc_id, g.gene_id AS ensembl_gene_id, {p('ensembl')} AS matched_by"
        f" FROM {shared}.ensembl_gene g{current_symbol_join(p, 'g.hgnc_id')}"
        f" WHERE g.gene_id IN ({p.list(upper)}) OR (g.hgnc_id IS NULL AND UPPER(g.name) IN ({p.list(upper)}))"
        " ORDER BY matched_by, ensembl_gene_id"
    ), p


def gene_names_query(hgnc_ids: list[str]) -> tuple[str, _sql.Params]:
    """Every name the tables can hold for ``hgnc_ids``: the current and previous symbols, and
    the Ensembl name, which the lookup leaves out when several genes had it."""
    p = _sql.Params()
    shared = _sql.shared_db()
    return (
        f"SELECT l.hgnc_id, l.id AS name FROM {shared}.hgnc_gene_lookup l"
        f" WHERE l.id_type = {p('symbol')} AND l.matched_by IN ({p.list(('current', 'previous'))})"
        f" AND l.hgnc_id IN ({p.list(hgnc_ids)})"
        " UNION"
        f" SELECT g.hgnc_id, g.name FROM {shared}.ensembl_gene g"
        f" WHERE g.name IS NOT NULL AND g.hgnc_id IN ({p.list(hgnc_ids)})"
        " ORDER BY hgnc_id, name"
    ), p


def gene_queries(gene: Gene, tenant: str) -> dict[str, tuple[str, _sql.Params]]:
    shared, tenant_db = _sql.shared_db(), _sql.tenant_db(tenant)
    queries: dict[str, tuple[str, _sql.Params]] = {}

    def add(name: str, build) -> None:
        p = _sql.Params()
        queries[name] = (build(p), p)

    # No LIMIT on a panel: it can repeat a row for each symbol of the gene, and gene_info drops
    # the repeats before it cuts the list.
    add("omim", lambda p: (
        f"SELECT panel AS condition_name, omim_phenotype_id, omim_gene_id, inheritance_code "
        f"FROM {shared}.omim_gene_panel gp WHERE {in_genes(p, 'gp', [gene])} ORDER BY panel"))
    add("hpo", lambda p: (
        f"SELECT hpo_term_id, hpo_term_name FROM {shared}.hpo_gene_panel gp "
        f"WHERE {in_genes(p, 'gp', [gene])} ORDER BY hpo_term_id"))
    add("orphanet", lambda p: (
        f"SELECT panel AS disorder, disorder_id, inheritance_code FROM {shared}.orphanet_gene_panel gp "
        f"WHERE {in_genes(p, 'gp', [gene])} ORDER BY panel"))
    add("ddd", lambda p: (
        f"SELECT panel FROM {shared}.ddd_gene_panel gp WHERE {in_genes(p, 'gp', [gene])} ORDER BY panel"))
    add("cosmic", lambda p: (
        f"SELECT panel FROM {shared}.cosmic_gene_panel gp WHERE {in_genes(p, 'gp', [gene])} ORDER BY panel"))
    # gene_panel_mv holds panel codes. LEFT JOIN: a value no panel has as code (an MV not refreshed yet) keeps its row.
    add("tenant_panels", lambda p: (
        f"SELECT DISTINCT m.panel AS code, pn.name_en AS name FROM {tenant_db}.gene_panel_mv m "
        f"LEFT JOIN {tenant_db}.panel pn ON pn.code = m.panel WHERE {in_genes(p, 'm', [gene])} ORDER BY code"))
    if gene.ensembl_gene_id:
        # gnomAD constraint is per transcript: the gene's transcripts come from
        # the Ensembl exon table (keyed by gene_id); versions are ignored.
        add("constraint", lambda p: (
            "SELECT DISTINCT c.transcript_id, c.pli, c.loeuf "
            f"FROM (SELECT DISTINCT split_part(t.transcript_id, '.', 1) AS transcript_id "
            f"      FROM {shared}.ensembl_exon_by_gene e, unnest(e.transcript_ids) AS t(transcript_id) "
            f"      WHERE e.gene_id = {p(gene.ensembl_gene_id)}) g "
            f"JOIN {shared}.gnomad_constraint c ON split_part(c.transcript_id, '.', 1) = g.transcript_id "
            f"ORDER BY c.pli DESC LIMIT {p(LIST_LIMITS['constraint'] + 1)}"))
    return queries
