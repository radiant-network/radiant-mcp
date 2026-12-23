"""A gene, as the tools resolve it."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Gene:
    """``symbol`` is the current one. ``hgnc_id`` is None for a gene that HGNC does not list."""

    symbol: str
    hgnc_id: str | None = None
    ensembl_gene_id: str | None = None

    @property
    def key(self) -> str:
        """The value of ``queries.gene_match.gene_key`` on the rows of the gene."""
        return self.hgnc_id or self.symbol
