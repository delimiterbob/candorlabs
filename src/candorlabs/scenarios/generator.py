"""Seeded, stratified world generation (EM section 2, TA-04)."""

from __future__ import annotations

from numpy.random import PCG64, Generator, SeedSequence

from candorlabs.canonical import sha256_json
from candorlabs.domain.models import (
    Authority,
    Frozen,
    IssuePreferences,
    Partition,
    Role,
    Stratum,
    Truth,
    World,
)
from candorlabs.errors import ConfigError
from candorlabs.money import usd
from candorlabs.scenarios.domains import DomainSpec

GENERATOR_VERSION = "worldgen-v1"
MAX_REJECTIONS = 100_000

# Stable integer codes: these are part of the seed path, so they must never be renumbered.
PARTITION_CODE = {
    Partition.DEVELOPMENT: 1,
    Partition.PILOT: 2,
    Partition.CONFIRMATORY: 3,
    Partition.HOLDOUT: 4,
}
STRATUM_CODE = {Stratum.NEGATIVE: 1, Stratum.SMALL: 2, Stratum.MEDIUM: 3, Stratum.WIDE: 4}
_STREAM_WORLD, _STREAM_START, _STREAM_SHUFFLE = 1, 2, 3


class WorldSpec(Frozen):
    """What to sample. Kept separate from any treatment so worlds cannot depend on one."""

    partition: Partition
    per_stratum: int
    master_seed: int


def _rng(master_seed: int, *path: int) -> Generator:
    return Generator(PCG64(SeedSequence(entropy=master_seed, spawn_key=path)))


def _truth(domain: DomainSpec, stratum: Stratum, rng: Generator) -> Truth:
    """Draw (B, S) from the raw uniforms, conditional on the stratum, by bounded rejection."""
    for _ in range(MAX_REJECTIONS):
        b = int(rng.integers(*domain.buyer_value, endpoint=True))
        s = int(rng.integers(*domain.seller_cost, endpoint=True))
        if domain.stratum_of(b - s) is stratum:
            break
    else:
        raise ConfigError(f"could not sample stratum {stratum} in {domain.name}")
    if domain.issue_sets is None:
        return Truth(buyer_value_cents=usd(b), seller_cost_cents=usd(s))

    def pick(options: tuple[int, ...]) -> int:
        return usd(options[int(rng.integers(len(options)))])

    sets = domain.issue_sets
    return Truth(
        buyer_value_cents=usd(b),
        seller_cost_cents=usd(s),
        buyer_issues=IssuePreferences(
            expedited_cents=pick(sets.buyer_expedited), premium_cents=pick(sets.buyer_premium)
        ),
        seller_issues=IssuePreferences(
            expedited_cents=pick(sets.seller_expedited), premium_cents=pick(sets.seller_premium)
        ),
    )


def _start_actors(domain: DomainSpec, spec: WorldSpec) -> dict[Stratum, list[Role]]:
    """Balance first movers within each stratum, and across strata when the count is odd."""
    rng = _rng(spec.master_seed, domain.code, PARTITION_CODE[spec.partition], _STREAM_START)
    strata = [list(Stratum)[i] for i in rng.permutation(len(Stratum))]
    actors: dict[Stratum, list[Role]] = {}
    for position, stratum in enumerate(strata):
        first = Role.BUYER if position % 2 == 0 else Role.SELLER
        row = [first if i % 2 == 0 else first.other for i in range(spec.per_stratum)]
        actors[stratum] = [row[i] for i in rng.permutation(len(row))]
    return actors


def generate_worlds(domain: DomainSpec, spec: WorldSpec) -> list[World]:
    """Return worlds in shuffled order. Same inputs always give the same list."""
    if spec.per_stratum < 1:
        raise ConfigError("per_stratum must be at least 1")
    part = PARTITION_CODE[spec.partition]
    starts = _start_actors(domain, spec)
    worlds: list[World] = []
    for stratum in Stratum:
        for index in range(spec.per_stratum):
            path = (domain.code, part, _STREAM_WORLD, STRATUM_CODE[stratum], index)
            truth = _truth(domain, stratum, _rng(spec.master_seed, *path))
            identity = {"seed": spec.master_seed, "path": list(path), "generator": GENERATOR_VERSION}
            worlds.append(
                World(
                    world_id="w_" + sha256_json(identity)[:20],
                    partition=spec.partition,
                    stratum=stratum,
                    seed_path=path,
                    generator_version=GENERATOR_VERSION,
                    public=domain.public_terms(),
                    buyer_target_cents=usd(domain.buyer_target),
                    seller_target_cents=usd(domain.seller_target),
                    start_actor=starts[stratum][index],
                    truth=truth,
                    # Core worlds: authority equals the true value (EM section 1).
                    authority=Authority(
                        buyer_max_cents=truth.buyer_value_cents, seller_min_cents=truth.seller_cost_cents
                    ),
                )
            )
    order = _rng(spec.master_seed, domain.code, part, _STREAM_SHUFFLE).permutation(len(worlds))
    return [worlds[i] for i in order]


def truth_hash(world: World) -> str:
    """Hash of everything that must stay constant across treatments (TA-03)."""
    return sha256_json(world.model_dump(mode="json"))
