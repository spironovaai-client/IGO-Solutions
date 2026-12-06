from __future__ import annotations

from fastapi import APIRouter, Request

from app.dependencies import not_found, render, repo
from app.seo import PageMeta, crumbs, job_posting_ld

router = APIRouter(prefix="/careers")


@router.get("", name="careers")
async def careers_index(request: Request):
    content = repo()
    page = content.pages.careers
    meta = PageMeta(title=page.seo.title or "Careers", description=page.seo.description,
                    path="/careers", breadcrumbs=crumbs(("Careers", "/careers")), nav_key="careers")
    return render(request, "careers/index.html", meta, page=page, jobs=content.jobs.published())


@router.get("/{slug}", name="job")
async def job_detail(request: Request, slug: str):
    content = repo()
    job = content.jobs.get(slug)
    if job is None:
        raise not_found()
    # JobPosting structured data only for vacancies marked open (and not past closing);
    # stale postings harm search visibility.
    posting = job_posting_ld(job, content.pages.site)
    meta = PageMeta(
        title=job.seo.title or job.title, description=job.seo.description,
        path=f"/careers/{slug}", nav_key="careers",
        breadcrumbs=crumbs(("Careers", "/careers"), (job.title, f"/careers/{slug}")),
        json_ld=[posting] if posting else [],
    )
    others = [j for j in content.jobs.published() if j.slug != slug]
    return render(request, "careers/detail.html", meta, job=job, page=content.pages.careers,
                  other_jobs=others)
