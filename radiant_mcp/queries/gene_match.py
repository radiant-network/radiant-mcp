"""SQL fragments that match rows on a gene: by HGNC id, which survives a renaming, and by
symbol only for the rows without one, as the ETL and the portal do."""

from .. import sql as _sql
from ..domain.genes import Gene


def gene_key(alias: str) -> str:
    return f"COALESCE({alias}.hgnc_id, {alias}.symbol)"


def in_genes(p: _sql.Params, alias: str, genes: list[Gene]) -> str:
    """The rows of ``genes``: ``gene_key`` in their keys, written on the bare columns so that
    StarRocks can push the filter down to the scan."""
    def among(column: str, values: list[str]) -> str:
        return f"{alias}.{column} = {p(values[0])}" if len(values) == 1 else f"{alias}.{column} IN ({p.list(values)})"

    ids = [g.hgnc_id for g in genes if g.hgnc_id]
    symbols = [g.symbol for g in genes if not g.hgnc_id]
    parts = []
    if ids:
        parts.append(among("hgnc_id", ids))
    if symbols:
        parts.append(f"({alias}.hgnc_id IS NULL AND {among('symbol', symbols)})")
    if not parts:
        raise _sql.InvalidInput("empty gene list")
    return f"({' OR '.join(parts)})"


def current_symbol_join(p: _sql.Params, hgnc_id: str) -> str:
    """Joins, as ``hg``, the current symbol of the gene ``hgnc_id``."""
    return f" LEFT JOIN {_sql.shared_db()}.hgnc_gene_lookup hg ON hg.id_type = {p('hgnc')} AND hg.id = {hgnc_id}"


def unnest_genes(cnv_alias: str) -> str:
    """The genes of a CNV, one row each, as ``g(symbol, hgnc_id)``: the two arrays are aligned."""
    return f"unnest({cnv_alias}.symbol, {cnv_alias}.hgnc_id) AS g(symbol, hgnc_id)"
