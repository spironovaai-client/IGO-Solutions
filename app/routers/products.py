from __future__ import annotations

from fastapi import APIRouter, Request

from app.dependencies import not_found, render, repo
from app.seo import PageMeta, crumbs, product_ld

router = APIRouter(prefix="/products")


@router.get("", name="products")
async def products_index(request: Request):
    content = repo()
    page = content.pages.products
    meta = PageMeta(title=page.seo.title or "Products", description=page.seo.description,
                    path="/products", breadcrumbs=crumbs(("Products", "/products")),
                    nav_key="products")
    products = content.products.published()
    categories: dict[str, list] = {}
    for p in products:
        categories.setdefault(p.category, []).append(p)
    return render(request, "products/index.html", meta, page=page, products=products,
                  categories=categories)


@router.get("/{slug}", name="product")
async def product_detail(request: Request, slug: str):
    content = repo()
    product = content.products.get(slug)
    if product is None:
        raise not_found()
    meta = PageMeta(
        title=product.seo.title or product.name, description=product.seo.description,
        path=f"/products/{slug}", nav_key="products",
        breadcrumbs=crumbs(("Products", "/products"), (product.name, f"/products/{slug}")),
        json_ld=[product_ld(product)],
    )
    return render(
        request, "products/detail.html", meta, product=product,
        related_products=content.resolve(content.products, product.related_products),
        related_services=content.resolve(content.services, product.related_services),
    )
