from __future__ import annotations

from fastapi import APIRouter, Request

from app.dependencies import not_found, render, repo
from app.seo import PageMeta, article_ld, crumbs

router = APIRouter(prefix="/news")


@router.get("", name="news")
async def news_index(request: Request):
    content = repo()
    page = content.pages.news
    meta = PageMeta(title=page.seo.title or "News", description=page.seo.description,
                    path="/news", breadcrumbs=crumbs(("News", "/news")), nav_key="news")
    return render(request, "news/index.html", meta, page=page, articles=content.latest_news(50),
                  tenders=content.tenders.published())


@router.get("/{slug}", name="article")
async def article_detail(request: Request, slug: str):
    content = repo()
    article = content.news.get(slug)
    if article is None:
        raise not_found()
    meta = PageMeta(
        title=article.seo.title or article.title, description=article.seo.description,
        path=f"/news/{slug}", og_type="article", nav_key="news",
        breadcrumbs=crumbs(("News", "/news"), (article.title, f"/news/{slug}")),
        json_ld=[article_ld(article)],
    )
    related = content.resolve(content.news, article.related)
    return render(request, "news/detail.html", meta, article=article, related=related,
                  related_products=content.resolve(content.products, article.related_products))
