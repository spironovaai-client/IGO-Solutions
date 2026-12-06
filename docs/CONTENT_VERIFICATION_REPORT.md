# Content verification report

**Project:** IGO Solutions website redesign
**Prepared:** 15 November 2026
**Sources reviewed:** the 28 rewritten page drafts plus their README index, `IGO Corporate Brochure.pdf` (14 pages), and the IGO emblem image.

News and Careers are now edited by IGO staff in the admin dashboard (`/admin`); the rest of this report covers the copy in `app/content/*.json`.

Nothing on the site is invented. Every statement comes from the drafts or the brochure. Where information is missing, the site shows a clearly marked placeholder. Placeholders render when `SHOW_CONTENT_PLACEHOLDERS=true`, which is the default outside production. With the setting off, unverified sections are hidden or replaced by neutral text.

The per-page list of open items is generated from the content files: see [content-pending-items.md](content-pending-items.md).

---

## 1. Items to resolve before launch

| # | Issue | Where it appears | What is needed |
|---|---|---|---|
| 1 | **ISO/IEC 27001 certificate shows validity only until 14 January 2027**, about two months after this report. | Certifications page, footer badge, homepage hero | Confirm recertification and supply the current certificate PDF. The certifications page shows a review warning until then. |
| 2 | **Job vacancies are not confirmed.** All four roles (.NET, Full Stack, Java, React.js) come from the old site. | Careers | Confirm which roles are open. Every role currently shows "Status to be confirmed". HR can mark each role open or closed in **Admin → Careers**. |
| 3 | **Tender status is unknown.** The only tender is dated 10 December 2025 and has no closing date, and the document links are hosted on SharePoint. | Tenders, News, homepage | Confirm status and deadline, and either supply working document links or approved copies to host on the site. |
| 4 | **Leadership profiles need each person's approval.** Biographies and photos were supplied on 16 November 2026 and copy-edited for the website: grammar and consistency only ("Igo" → "IGO", "Cheif" → "Chief", "Madurai Kamraj" → "Madurai Kamaraj", "Madras University" → "University of Madras", terminal names spelled the same in every profile, e.g. "Euromax" → "Euromax Rotterdam", "Jebel Ali T3" → "Jebel Ali Terminal 3"). Wording kept where the original was ambiguous (e.g. "degrees in Statistics"). Suresh Kumar's profile says IGO was founded in **2007**, which could also fill the About page's founding milestone. | /leadership, profile pages, About | Each person confirms their text, title and photo. Admin or HR can edit any profile under **Admin → Leadership**. Confirm the founding year before using it elsewhere. |
| 5 | **Privacy policy is a technical draft only.** It accurately describes the contact form and the single strictly necessary cookie, but it is not legal text. | /privacy-policy | An approved policy covering the data controller, legal basis, retention, data subject rights and international transfers (GDPR applies to the .eu domain). |
| 6 | **Contact form email delivery** needs SMTP credentials. In development, submissions are written to `var/outbox/`. | Contact | SMTP host, account and sending address. A dedicated sender such as `no-reply@igosolutions.eu` is recommended, with SPF and DKIM set up. |

## 2. Inconsistencies in the source material

| Topic | What the sources say | How the site handles it |
|---|---|---|
| Offices | The homepage draft lists 4 office countries (India, UAE, UK, Australia). The contact draft lists 5 addresses, adding New Zealand. | All 5 addresses are shown. New Zealand carries a review note. |
| "United Kingdom" office | The address is PO Box 145, Douglas, **Isle of Man**. The Isle of Man is a Crown Dependency, not part of the UK. | Labelled "Isle of Man", with a review note asking IGO to confirm the preferred label. |
| UAE address | "Unit No.3O-01-510": "3O" is probably "30". | Shown exactly as supplied, with a review note. |
| Product list | The website lists 7 products, including AICON. The brochure covers 7 products, including **AI-RTLS** (not on the website) and excluding AICON. | 8 products are published. **AI-RTLS** is marked "Publication approval" pending. To hide it, set `"published": false` in `products.json`. |
| Brochure description | The brochure draft says it introduces "services and its software product portfolio". The actual PDF covers products only. | The brochure page describes the real contents (7 two-page product overviews). |
| News | The newest article is from March 2021. `news.html` was the source for both the news index and the ICTSI announcement. | The ICTSI article gets its own page at `/news/ictsi-ai-yard-management`, and `news.html` redirects to `/news`. A placeholder asks for recent news. |
| AICON modules | The module names (VesselSight, BerthSight, YardSight, PortSight, EquipmentSight, AlertSight) appear only in the WorldCargo News synopsis. | Shown on the AICON page and in the homepage orbit graphic, attributed to the WorldCargo News coverage. Module descriptions are pending. |
| Healthcare | Listed only as an item in the old site's industry navigation. | Shown as an industry, with the neutral text "Listed among the industries IGO serves". Scope to be confirmed. |
| Brochure tool names | i-PERFORM references "MF Load Runner" (Micro Focus, now OpenText). The brochure also has typos such as "Si-PERFORM" and "Over 1000+". | The site uses corrected wording ("Micro Focus LoadRunner", "over 1,000"). Trademark naming is to be confirmed. |
| Generic placeholders in the drafts | All 7 product drafts share the same "Target users" sentence, and all 5 service drafts share the same "Business value" sentence. | The shared service sentence is shown once per page as "How we deliver". Product target users are a placeholder. Benefits come from the brochure where it has them. |

## 3. Copy written for the new site (needs approval)

These lines are new marketing copy derived from the drafts. They are not original IGO text. Each is defined in the JSON files and can be edited there.

- Homepage hero: "Engineering intelligent solutions for ports, shipping and logistics", marked `proposed_copy: true` in `pages.json`. It adapts the headline direction suggested in the brief.
- Section headings, such as "Specialists in container terminal technology", "From the quay to the gate", "Applying AI to real terminal decisions", "Proven in live terminal operations", "Five services, one terminal-focused team" and "Specialists, not generalists".
- Grouping of products into families: "Process & training", "Testing & automation", "Analytics & AI".
- The operational-domain cards (Waterside, Yard, Landside and gate, Equipment and automation, Finance and billing, Process and people). Each one summarizes capabilities stated in the product drafts and brochure.
- Product taglines not taken from the brochure: i-CATS, i-BPM, i-KNOW and AICON.

## 4. Figures and claims shown on the site, with sources

| Claim | Source |
|---|---|
| 900+ person-years, 70+ professionals, nearly two decades | About draft (company profile) |
| 9 countries with project delivery | About draft (global delivery list) |
| 8 proprietary products | Counted from published products (7 on the website plus AI-RTLS) |
| i-CATS: 75–80% faster test turnaround, 50–60% lower test cost, 70–80% more coverage, 1,000+ artefacts | Corporate brochure, pages 7–8. **Confirm these may be published and how they were measured.** |
| i-KNOW: 100+ out-of-the-box dashboards | Corporate brochure, page 11 |
| AI-RTLS before/after table and business gains | Corporate brochure, pages 1–2 (qualitative) |
| ISO/IEC 27001:2022, registration 99 310 00452, initial certification 15 January 2024 | ISO certificate draft |
| ICTSI / Avlino collaboration at MICT, March 2021 | News drafts |

Numbers are animated only where they are verified. Ranges (such as "75–80%") are shown as static text.

## 5. Third-party names and rights

- **Customer logos:** none are shown. The old page was image-only, and logo permissions are unknown. Placeholder tiles appear in review mode only.
- **Partners:** Avlino is listed as a business partner (from the news drafts), and TIBCO Nimbus as a technology used in i-BPM. Both carry a review note. No partner names were inferred from images.
- **WorldCargo News:** only a rewritten synopsis is shown, with a rights note. The original article and its images are not reproduced. A link to the original is pending.
- **Imagery:** no third-party photography is used. The port scene, product interfaces, globe and diagrams are original SVG or WebGL created for this site. Product interfaces are captioned "Illustrative interface, not a product screenshot".
- **Brochure:** IGO's own PDF is offered for download unchanged. Its cover is shown as a thumbnail.

## 6. Assets requested from IGO

1. A vector (SVG) version of the logo, including the "igo Solutions" wordmark. The site currently uses the supplied emblem PNG with a text label, and the logo itself is not altered.
2. Approved product screenshots and demo videos for each product.
3. Team, office and project photography, if desired.
4. The current ISO certificate PDF.
5. Tender documents, or working links to them.
6. A compressed web version of the brochure. The current PDF is 12.6 MB, and under 4 MB is recommended.
7. Social media profile URLs (LinkedIn and others) for the footer and structured data. None were supplied.
8. The founding year, plus any other dated milestones for the About timeline.
