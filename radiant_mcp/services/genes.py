"""Gene resolution through the HGNC lookup table of the ETL.

It knows the current symbol, the previous symbols and the Ensembl id of each gene. The
aliases are left out (HER2, P53): they are not official names, and many are ambiguous.
"""


from .. import sql as _sql
from ..domain.genes import Gene
from ..queries.genes import gene_lookup_query, gene_names_query


def resolve_gene(token: str, name: str) -> Gene | None:
    """The gene of a symbol, current or previous, or of an Ensembl gene id; None when unknown."""
    return resolve_genes(token, [name])[name]


def resolve_genes(token: str, names: list[str]) -> dict[str, Gene | None]:
    """Each of ``names`` mapped to its gene, None when unknown, in one query."""
    for name in names:
        _sql.symbol(name)
    if not names:
        return {}
    found: dict[str, Gene] = {}
    for row in _sql.run(token, *gene_lookup_query(list(dict.fromkeys(names)))):
        gene = Gene(row["symbol"], row.get("hgnc_id"), row.get("ensembl_gene_id"))
        # The best match comes first, but of the Ensembl ids of a gene, the one asked for wins.
        best = found.setdefault(row["name"], gene)
        if gene.ensembl_gene_id == row["name"] and gene.hgnc_id == best.hgnc_id:
            found[row["name"]] = gene
    return {name: found.get(name.upper()) for name in names}


def names_in_tables(token: str, names: list[str]) -> dict[str, list[str]]:
    """Each of ``names`` that designates a gene, mapped to itself and every symbol of that gene.

    For the portal filters that compare the symbol as the tables hold it: that of the VEP or
    Ensembl release, which HGNC can have renamed since. An unknown name is left out.
    """
    genes = {name: gene for name, gene in resolve_genes(token, names).items() if gene}
    ids = list(dict.fromkeys(gene.hgnc_id for gene in genes.values() if gene.hgnc_id))
    symbols: dict[str, list[str]] = {}
    if ids:
        for row in _sql.run(token, *gene_names_query(ids)):
            symbols.setdefault(row["hgnc_id"], []).append(row["name"])
    return {name: list(dict.fromkeys([name, gene.symbol, *symbols.get(gene.hgnc_id, [])]))
            for name, gene in genes.items()}


def not_found_message(gene: str) -> str:
    """What the agent reads when ``resolve_gene`` finds nothing: how to retry."""
    return (f"Gene {gene!r} not found. Use the official HGNC symbol (e.g. ERBB2, not HER2) or the Ensembl "
            "gene id: aliases, and previous symbols shared by several genes, are not resolved.")
