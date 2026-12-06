# Website admin guide

This guide is for IGO staff who update the website. Administrators manage **News**, **Careers** and **Leadership**; HR staff manage **Careers** and **Leadership**.

**Sign in:** `https://igosolutions.eu/admin`. You'll be signed out automatically after 30 minutes of inactivity.

---

## Your account

- **Roles.** An **Administrator** can manage News, Careers, Leadership, Users and the Activity log. An **HR** user can manage Careers and Leadership.
- **Changing your password.** Use **My account** (bottom of the menu). Passwords need at least 12 characters, and a short sentence you'll remember works well. Changing it signs you out on other devices.
- **Forgotten password?** Ask an administrator to set a temporary one for you under **Users**.
- **Account locked?** After 5 wrong passwords in a row the account locks for 15 minutes. Wait, or ask an administrator to reset your password, which also unlocks the account.

## The dashboard

The dashboard shows what needs attention, for example vacancies still marked "To be confirmed", an open vacancy whose closing date has passed, or the ISO certificate nearing its expiry. It also shows recently changed items and recent activity.

## Vacancies (Careers)

### Add a vacancy
1. Go to **Careers → New vacancy**.
2. Fill in the **Job title** and **Summary**. Location, employment type and experience are optional but recommended.
3. Choose the **Vacancy status**:
   - **Open**: shows an "Open" badge, and the role is listed in Google job search.
   - **Closed**: the page stays visible with a "This vacancy is now closed" notice.
   - **To be confirmed**: shown with "Status to be confirmed".
4. Optionally set a **Closing date**. If you leave it empty, the site shows "Open until filled".
5. Add **Responsibilities** and **Skills**, one per line.
6. Choose **Save draft** to keep working privately, or **Publish** to make it live.

### Update or close a vacancy
Open it from the list, change the fields or the vacancy status, then choose **Update vacancy**. The live page changes straight away.

### Remove a vacancy
- **Unpublish** hides it from the website but keeps it as a draft.
- **Move to trash** removes it from the website. You can restore it from the **Trash** tab.
- **Delete forever** (Trash tab only) removes it permanently.

## News

### Write an article
1. Go to **News → New article**.
2. Fill in the **Title**, a short **Summary** (shown on news cards) and the **Article text**. Leave an empty line between paragraphs.
3. Choose a **Category** and the **Publication date**. If you only know the month, set "Show the date as" to "Month and year only".
4. Optionally add a **Cover image** (JPG, PNG or WebP, at least 600 pixels wide; the form shows the size limit, which is 8 MB on a server and 3.5 MB on Vercel). Landscape images work best. Always fill in **Image description**, which tells people using screen readers what the picture shows.
5. Optionally tick **Related products** and **Related articles**. They appear as links beside the article.
6. **Save draft** or **Publish**.

Use only images IGO owns or has permission to publish. Images are resized and optimised automatically.

## Leadership profiles

Published profiles appear on the **Leadership** page (`/leadership`), as individual profile pages (`/leadership/name`) and in the Leadership section of the **About** page.

### Add or update a profile
1. Go to **Leadership → New profile**, or open an existing profile from the list.
2. Fill in **Full name**, **Job title**, **Show in** (Founders or Leadership team), a **Short introduction** (shown on cards) and the **Biography**. Leave an empty line between paragraphs.
3. Optionally add a **Photo**: a head-and-shoulders portrait, at least 600 pixels wide. The upload is re-encoded automatically, which removes camera and location details.
4. Use the **Framing** sliders (left/right, up/down, zoom) until the face sits comfortably in both previews: the card and the small round photo. **Reset framing** returns to the default.
5. Optionally fill in the **Highlights**, one item per line: focus areas, terminal and automation programmes, previous roles, education, awards, and a LinkedIn profile link.
6. **Save draft** or **Publish**.

Tips:
- **Use the same spelling for programmes** across profiles (e.g. "Euromax Rotterdam"). The Leadership page groups identical names and shows everyone who worked on each programme.
- **Order:** founders are always shown first. Within each group, profiles follow **Position on the page** (under Advanced): lower numbers come first.
- **Plain text only.** HTML tags and codes are refused, and names may contain letters, spaces, hyphens, apostrophes and full stops only. The form explains anything it can't accept.
- Publish a profile only after the person has approved their text and photo.

### Preview
Choose **Preview saved version** on any article, vacancy or profile to see exactly how the page will look, including drafts. Visitors can't see drafts.

## Advanced settings (optional)

Each form has an **Advanced** section:

| Setting | What it's for |
|---|---|
| Web address | The end of the page address (e.g. `/careers/java-developer`). It's filled in automatically. If you change it on a published page, the old address keeps working. |
| Search engine title and description | What Google shows. Leave them empty to use the title and summary. |
| Old addresses | Links from the old website that should lead to this page. Leave these as they are. |
| Content still needed | An internal checklist. Never shown on the live site. |
| Sort order / Position on the page | Lower numbers are listed first. |

## Users (administrators)

- **Add user** creates an account with a temporary password. Use **Generate a strong password**, and share it with the person securely (not in the same email as the username).
- To remove access, **deactivate** the account rather than deleting it. Deactivating signs the person out immediately.
- The last remaining administrator can't be removed or demoted.

## Activity log (administrators)

Every sign-in (including failed attempts) and every change to news, careers, leadership profiles and users is recorded with the time, the person and their IP address. HR users see the vacancy and leadership changes on their dashboard.

## Good practice

- Keep each vacancy's status current: mark roles **Closed** when they're filled.
- When someone leaves, **unpublish** or **move their profile to the trash** the same day.
- Never share accounts. Each person should have their own.
- Sign out on shared computers.
