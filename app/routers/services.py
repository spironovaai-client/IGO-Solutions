from __future__ import annotations

from fastapi import APIRouter, Request

from app.dependencies import not_found, render, repo
from app.seo import PageMeta, crumbs, service_ld

router = APIRouter(prefix="/services")


@router.get("", name="services")
async def services_index(request: Request):
    content = repo()
    page = content.pages.services
    meta = PageMeta(title=page.seo.title or "Services", description=page.seo.description,
                    path="/services", breadcrumbs=crumbs(("Services", "/services")),
                    nav_key="services")
    return render(request, "services/index.html", meta, page=page,
                  services=content.services.published(), products=content.products.published())


@router.get("/{slug}", name="service")
async def service_detail(request: Request, slug: str):
    content = repo()
    service = content.services.get(slug)
    if service is None:
        raise not_found()
    meta = PageMeta(
        title=service.seo.title or service.title, description=service.seo.description,
        path=f"/services/{slug}", nav_key="services",
        breadcrumbs=crumbs(("Services", "/services"), (service.title, f"/services/{slug}")),
        json_ld=[service_ld(service)],
    )
    return render(
        request, "services/detail.html", meta, service=service,
        related_products=content.resolve(content.products, service.related_products),
        related_services=content.resolve(content.services, service.related_services),
    )
