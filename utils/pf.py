from bs4 import BeautifulSoup
import re, json, requests
from urllib.parse import urlsplit
from utils.helpers import find_all_image_urls

def extract_propertyfinder_fields(html: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")

    row = {
        "Property Name*": "",
        "Seller Name*": "",
        "Developer Name": "",
        "Property Type*": "",
        "Description": "",
        "Location": "",        
        "Country*": "UAE",
        "Bathrooms*": "",
        "Bedrooms*": "",
        "Google Map URL*": "",
        "Latitude": "",
        "Longitude": "",
        "Property Area*": "",
        "Plot Area (sq ft)": "",
        "Total Floors": "",
        "Instant Buy": "",
        "Purchase Price*": "",
        "Down-payment Type": "",
        "Down-payment Value": "",
        "Down-payment Price": "",
        "Service Charge": "",
        "Handover Date (Quarter)": "",
        "Handover Date (Year)": "",
        "Completion Status*": "",
        "Furnishing Status*": "",
        "Year Build": "",
        "Reference Number": "",
        
        # Regulatory
        "Permit Number": "",
        "Trakheesi Permit": "",
        "BRN": "",
        "DED": "",
        "RERA": "",
        "Zone Name": "",
        "Registered Agency": "",
        "ARRA": "",
    }

    # ---------------- PROPERTY NAME ----------------
    desc_div = soup.find("div", id="description")
    if desc_div:
        h1 = desc_div.find("h1", class_="styles_desktop_title__j0uNx") or desc_div.find("h1")
        if h1:
            row["Property Name*"] = h1.get_text(strip=True)

    # ---------------- SELLER NAME (Agent) ----------------
    agent_el = soup.select_one('p[data-testid="property-detail-agent-name"]')
    if agent_el:
        row["Seller Name*"] = agent_el.get_text(strip=True)

    # ---------------- DESCRIPTION ----------------
    if desc_div:
        article = desc_div.select_one('div[data-testid="description-section"] article[data-testid="dynamic-sanitize-html"]')
        if article:
            text = article.get_text("\n", strip=True)
            lines = [line.strip() for line in text.splitlines()]
            text_clean = "\n".join([ln for ln in lines if ln])
            row["Description"] = text_clean

    # ---------------- PROPERTY TYPE ----------------
    type_el = soup.select_one('p[data-testid="property-details-type"]')
    if type_el:
        row["Property Type*"] = type_el.get_text(strip=True)

    # ---------------- PROPERTY AREA ----------------
    area_el = soup.select_one('p[data-testid="property-details-size"]')
    if area_el:
        row["Property Area*"] = area_el.get_text(strip=True)

    # ---------------- BEDROOMS ----------------
    bed_el = soup.select_one('p[data-testid="property-details-bedrooms"]')
    if bed_el:
        row["Bedrooms*"] = bed_el.get_text(strip=True)

    # ---------------- BATHROOMS ----------------
    bath_el = soup.select_one('p[data-testid="property-details-bathrooms"]')
    if bath_el:
        row["Bathrooms*"] = bath_el.get_text(strip=True)

    # ---------------- PURCHASE PRICE ----------------
    price_el = soup.select_one('span[data-testid="property-price-value"]')
    if price_el:
        row["Purchase Price*"] = "AED " + price_el.get_text(strip=True)

    # ---------------- JSON-LD (LAT/LON + LOCATION) ----------------
    script_tag = soup.find("script", {"id": "plp-schema", "type": "application/ld+json"})
    if script_tag:
        try:
            data = json.loads(script_tag.string)
            main_entity = data.get("mainEntity", {}).get("mainEntity", {})

            # GEO
            geo = main_entity.get("geo", {})
            if geo:
                row["Latitude"] = str(geo.get("latitude", ""))
                row["Longitude"] = str(geo.get("longitude", ""))
                if row["Latitude"] and row["Longitude"]:
                    row["Google Map URL*"] = f"https://www.google.com/maps?q={row['Latitude']},{row['Longitude']}"

            # LOCATION
            address = main_entity.get("address", {})
            if isinstance(address, dict):
                row["Location"] = address.get("name", "")
        except Exception as e:
            print("Error parsing JSON-LD:", e)

    # ---------------- REGULATORY INFO ----------------
    regulatory_div = soup.find("div", class_="styles_desktop_content__Z_YaU")
    if regulatory_div:
        # Reference Number
        ref_el = regulatory_div.select_one('p[data-testid="property-regulatory-reference"]')
        if ref_el:
            row["Reference Number"] = ref_el.get_text(strip=True)

        # Collect all regulatory value <p>
        license_texts = regulatory_div.find_all("p", class_="styles_desktop_value__mxst1")
        for txt_el in license_texts:
            txt = txt_el.get_text(strip=True)
            if ("L.L.C" in txt or "LLC" in txt or "REAL ESTATE" in txt.upper()) and not row["Registered Agency"]:
                row["Registered Agency"] = txt
            elif txt.isdigit() and not row["DED"]:
                row["DED"] = txt

        # Permit Number
        permit_el = regulatory_div.select_one('p[data-testid="property-regulatory-agent-license-no"]')
        if permit_el:
            row["Permit Number"] = permit_el.get_text(strip=True)

        # BRN fallback
        all_vals = [el.get_text(strip=True) for el in license_texts]
        if all_vals:
            for v in reversed(all_vals):
                if v.isdigit():
                    row["BRN"] = v
                    break

        # Zone Name
        zone_label = regulatory_div.find(lambda tag: tag.name == "p" and "Zone name" in tag.get_text())
        if zone_label:
            next_val = zone_label.find_next_sibling("p", class_="styles_desktop_value__mxst1")
            if next_val:
                row["Zone Name"] = next_val.get_text(strip=True)

    # ---------------- TRAKHEESI PERMIT (resolve redirect) ----------------
    qr_div = soup.find("div", {"data-testid": "property-regulatory-qr-code"})
    if qr_div:
        link = qr_div.find("a", href=True)
        if link:
            raw_url = link["href"]
            try:
                response = requests.get(raw_url, allow_redirects=True, timeout=10)
                row["Trakheesi Permit"] = response.url  
            except Exception as e:
                print("Error resolving Trakheesi link:", e)
                row["Trakheesi Permit"] = raw_url  

    # ---------------- DEVELOPER NAME ----------------
    if row.get("Registered Agency"):
        row["Developer Name"] = row.get("Registered Agency")
    else:
        broker_name_container = soup.find("div", class_="styles_desktop_broker__name__container__Rnz1J")
        if broker_name_container:
            link = broker_name_container.find("a", href=True)
            if link:
                href = link["href"]
                m = re.search(r'/broker/([^/]+)', href)
                if m:
                    slug = m.group(1)
                    slug = re.sub(r'-\d+$', '', slug)
                    row["Developer Name"] = slug.replace('-', ' ').title()

    return row

def filter_propertyfinder_images(urls):
    kept = []
    pattern = re.compile(r"/(\d{2,4})/(\d{2,4})/MODE/", re.I)
    for u in urls:
        host = urlsplit(u).netloc.lower()
        if "propertyfinder.ae" not in host:
            continue
        m = pattern.search(u)
        if not m:
            continue
        try:
            w, h = int(m.group(1)), int(m.group(2))
        except Exception:
            continue
        if w >= 200 and h >= 200:
            kept.append(u)
    return kept

def pick_highest_resolution(urls):
    key_re = re.compile(r"(.*/\d+)/(\d+)/MODE/([^/]+)/([^/]+)\.(jpg|jpeg|webp)$", re.I)
    buckets, leftovers = {}, []
    for u in urls:
        m = key_re.match(u)
        if not m:
            leftovers.append(u)
            continue
        key = m.group(4)
        try:
            w = int(m.group(2))
            h = int(m.group(3)) if m.group(3).isdigit() else 0
        except Exception:
            w, h = 0, 0
        area = w * h
        best = buckets.get(key)
        if not best or area > best[0]:
            buckets[key] = (area, u)
    best_urls = [t[1] for t in buckets.values()]
    return sorted(set(best_urls + leftovers))

def extract_gallery_images_propertyfinder(raw_html: str):
    return pick_highest_resolution(filter_propertyfinder_images(find_all_image_urls(raw_html)))
