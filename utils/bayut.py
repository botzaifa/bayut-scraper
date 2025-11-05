from bs4 import BeautifulSoup
import re
from urllib.parse import urlsplit
from utils.helpers import find_all_image_urls
from utils.helpers import _first
from utils.helpers import _jsonlds
from utils.helpers import _get_residence

def extract_bayut_fields(html: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    lds  = _jsonlds(soup)
    res  = _get_residence(lds)

    row = {
        "Property Name*": "",
        # "Developer Name": "",
        "Seller Name*": "",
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
        "Trakheesi Permit Link": "",
        "BRN": "",
        "DED": "",
        "RERA": "",
        "Zone Name": "",
        "Registered Agency": "",
        "ARRA": "",

    }

    # Property Name
    h1 = soup.find("h1")
    if h1:
        row["Property Name*"] = h1.get_text(strip=True)

    # Description
    desc_el = soup.select_one('[aria-label="Property description"]') \
        or soup.find("div", {"data-testid": "listing-description"})
    if desc_el:
        row["Description"] = desc_el.get_text(" ", strip=True)

    # Location
    loc_el = soup.find("div", {"aria-label": "Property header"})
    if loc_el:
        row["Location"] = loc_el.get_text(" ", strip=True)

    # Country from JSON-LD
    if res and isinstance(res.get("address"), dict):
        row["Country*"] = res["address"].get("addressCountry", "UAE")

    # Beds / Baths / Area from JSON-LD (fallbacks)
    if res:
        row["Bedrooms*"] = str((res.get("numberOfRooms") or {}).get("value", "")) or row["Bedrooms*"]
        row["Bathrooms*"] = str(res.get("numberOfBathroomsTotal", "")) or row["Bathrooms*"]
        row["Property Area*"] = str((res.get("floorSize") or {}).get("value", "")) or row["Property Area*"]

    # ---------- SPECIFIC MAPPING FOR Beds / Baths / Area (FROM THE ELEMENT YOU SHARED) ----------
    def _grab_feature(label_regex: str) -> str:
        el = soup.find("span", {"aria-label": re.compile(label_regex, re.I)})
        if not el:
            return ""
        val_el = el.find("span", class_="_3458a9d4") or el
        return val_el.get_text(" ", strip=True)

    beds  = _grab_feature(r"^Beds$")
    baths = _grab_feature(r"^Baths$")
    area  = _grab_feature(r"^Area$")

    if beds:  row["Bedrooms*"]      = beds        
    if baths: row["Bathrooms*"]     = baths       
    if area:  row["Property Area*"] = area        

    for spec in soup.find_all("span", {"aria-label": True}):
        label = spec["aria-label"].strip().lower()
        inner_val = spec.find("span", class_="_3458a9d4")
        value = (inner_val.get_text(" ", strip=True)
                 if inner_val else spec.get_text(" ", strip=True))

        if "reference" in label:
            row["Reference Number"] = value
        elif "total floors" in label:
            row["Total Floors"] = value
        elif "year of completion" in label:
            row["Year Build"] = value
        elif "handover date" in label:
            val = value.upper()
            if re.match(r"Q\d\s+\d{4}", val):
                q, y = val.split()
                row["Handover Date (Quarter)"] = q
                row["Handover Date (Year)"] = y
            elif re.match(r"\d{4}", val):
                row["Handover Date (Year)"] = val

    # Price
    for o in lds:
        if o.get("@type") == "ItemPage" and isinstance(o.get("mainEntity"), dict):
            offers = o["mainEntity"].get("offers") or []
            if isinstance(offers, list) and offers:
                ps = offers[0].get("priceSpecification", {})
                row["Purchase Price*"] = ps.get("price", "")

    # Property Type
    m = re.search(r'"property_type"\s*:\s*"([^"]+)"', html, re.I)
    if m:
        row["Property Type*"] = m.group(1).rstrip("s").title()

    # Seller Name
    for o in lds:
        if o.get("@type") == "ItemPage":
            me = o.get("mainEntity") or {}
            off = (me.get("offers") or [{}])[0]
            offeredBy = off.get("offeredBy") or {}
            org = offeredBy.get("parentOrganization") or {}
            row["Seller Name*"] = _first(org.get("name",""), offeredBy.get("name",""))

    # Completion Status
    m = re.search(r'"completion_status"\s*:\s*"([^"]+)"', html, re.I)
    if m:
        row["Completion Status*"] = m.group(1).replace("-", " ").title()

    # Instant Buy rule
    if row["Completion Status*"].lower() == "under construction":
        row["Instant Buy"] = ""
    else:
        row["Instant Buy"] = "Yes"

    # Furnishing Status
    furnish_el = soup.find("li", {"aria-label": "Property furnishing status"})
    if furnish_el:
        val = furnish_el.get_text(" ", strip=True)
        if "Furnish" in val:
            val = val.split()[-1]
        row["Furnishing Status*"] = val

    # Regulatory info
    for li in soup.select("ul._7d2126bd li"):
        label_el = li.find("div", class_="_52bcc5bc")
        value_el = li.find("span", class_="_677f9d24")
        if not label_el or not value_el:
            continue

        label = label_el.get_text(strip=True).lower()
        value = value_el.get_text(strip=True)

        if "permit number" in label:
            row["Permit Number"] = value
        elif "zone name" in label:
            row["Zone Name"] = value
        elif "registered agency" in label:
            row["Registered Agency"] = value
        elif label == "ded":
            row["DED"] = value
        elif label == "rera":
            row["RERA"] = value
        elif label == "arra":
            row["ARRA"] = value
        elif label == "brn":
            row["BRN"] = value

    for a in soup.find_all("a", href=True):
        text = a.get_text(" ", strip=True)
        if re.search(r"Trakheesi Permit", text, re.I):
            row["Trakheesi Permit Link"] = a["href"]
            break

    # Lat/Lon
    if res and isinstance(res.get("geo"), dict):
        row["Latitude"] = str(res["geo"].get("latitude",""))
        row["Longitude"] = str(res["geo"].get("longitude",""))

    if (not row["Latitude"] or not row["Longitude"]) and lds:
        for obj in lds:
            if isinstance(obj, dict) and isinstance(obj.get("geo"), dict):
                row["Latitude"] = str(obj["geo"].get("latitude",""))
                row["Longitude"] = str(obj["geo"].get("longitude",""))
                break

    # Google Maps URL
    if row["Latitude"] and row["Longitude"]:
        row["Google Map URL*"] = f"https://www.google.com/maps?q={row['Latitude']},{row['Longitude']}"

    return row

def filter_property_images(urls):
    pattern = re.compile(r"-800x600\.webp$", re.I)
    kept = []
    for u in urls:
        host = urlsplit(u).netloc.lower()
        if "bayut" not in host:
            continue
        if pattern.search(u):
            kept.append(u)
    return kept

def extract_gallery_images_bayut(raw_html: str):
    all_urls = find_all_image_urls(raw_html)
    return sorted(set(filter_property_images(all_urls)))

