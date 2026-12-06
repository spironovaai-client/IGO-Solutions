"""Leadership team: overview and individual profiles (database-managed by Admin and HR)."""

from __future__ import annotations

from fastapi import APIRouter, Request

from app.dependencies import not_found, render, repo
from app.schemas.content import LeaderProfile
from app.seo import PageMeta, crumbs, person_ld

router = APIRouter(prefix="/leadership")


def programmes(leaders: list[LeaderProfile]) -> list[tuple[str, list[LeaderProfile]]]:
    """Terminal and automation programmes named in the profiles, with the leaders who list them.

    Most-shared programmes first. Names are matched case- and space-insensitively."""
    names: dict[str, str] = {}
    people: dict[str, list[LeaderProfile]] = {}
    for leader in leaders:
        for project in leader.projects:
            key = " ".join(project.lower().split())
            names.setdefault(key, project)
            group = people.setdefault(key, [])
            if leader not in group:
                group.append(leader)
    return sorted(((names[k], v) for k, v in people.items()), key=lambda kv: (-len(kv[1]), kv[0].lower()))


def split_teams(leaders: list[LeaderProfile]) -> tuple[list[LeaderProfile], list[LeaderProfile]]:
    founders = [p for p in leaders if p.team == "founders"]
    return founders, [p for p in leaders if p.team != "founders"]


@router.get("", name="leadership")
async def leadership(request: Request):
    content = repo()
    page = content.pages.leadership
    leaders = content.leaders.published()
    founders, team = split_teams(leaders)
    meta = PageMeta(title=page.seo.title or "Leadership", description=page.seo.description, path="/leadership",
                    breadcrumbs=crumbs(("About", "/about"), ("Leadership", "/leadership")), nav_key="about")
    return render(request, "leadership/index.html", meta, page=page, leaders=leaders, founders=founders,
                  team=team, programmes=programmes(leaders))


def profile_meta(leader: LeaderProfile) -> PageMeta:
    path = f"/leadership/{leader.slug}"
    return PageMeta(title=leader.seo.title or f"{leader.name}, {leader.role}", description=leader.seo.description,
                    path=path, og_type="profile", nav_key="about", json_ld=[person_ld(leader)],
                    breadcrumbs=crumbs(("About", "/about"), ("Leadership", "/leadership"), (leader.name, path)))


@router.get("/{slug}", name="leader_profile")
async def leader_profile(request: Request, slug: str):
    content = repo()
    leader = content.leaders.get(slug)
    if leader is None:
        raise not_found()
    others = [p for p in content.leaders.published() if p.slug != slug]
    return render(request, "leadership/detail.html", profile_meta(leader), leader=leader, others=others)
