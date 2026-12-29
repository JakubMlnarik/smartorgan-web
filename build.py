#!/usr/bin/env python3
"""
Static site generator for smartorgan.cz.

Usage:  python3 build.py

Content lives in content/{lang}/ — just the <div class="text"> interior.
Metadata (title, h1, active page, keywords, description)
is defined in the PAGES list below.

Edit content or metadata, then run build.py to regenerate all HTML files.
"""

import html
import json
import os
import re
import shutil
from datetime import datetime, timezone

try:
    from PIL import Image, ImageOps  # type: ignore[import-not-found]
    HAS_PILLOW = True
except ImportError:
    HAS_PILLOW = False

    class _MissingPillow:
        LANCZOS = None

        @staticmethod
        def open(*args, **kwargs):
            raise RuntimeError("Pillow is not installed")

        @staticmethod
        def new(*args, **kwargs):
            raise RuntimeError("Pillow is not installed")

        @staticmethod
        def contain(*args, **kwargs):
            raise RuntimeError("Pillow is not installed")

    Image = _MissingPillow
    ImageOps = _MissingPillow
    print("⚠  Pillow not installed — thumbnails will not be generated.")
    print("   Install with: pip install Pillow")

# ── Helper ─────────────────────────────────────────────────────────────────

def active_class(page_id, current):
    """Return ' class=\"active\"' if page_id matches current, else empty string."""
    return ' class="active"' if page_id == current else ''


# Gallery cells (see p.images in styles.css) are about 337 x 220 CSS px:
# three per row with a 16px gap inside the 1120px frame. Thumbnails are sized
# to *cover* that cell at THUMB_DPR device pixels per CSS pixel, so they stay
# sharp on HiDPI screens. A fixed height was used before, which made portrait
# shots far too small: the cell is landscape, so object-fit: cover stretches a
# narrow portrait thumbnail across the full cell width.
GALLERY_CELL_W = 337
GALLERY_CELL_H = 220
THUMB_DPR = 2


def _thumb_target_size(img):
    """Size a thumbnail must have to cover the gallery cell at THUMB_DPR,
    preserving the source aspect ratio (the CSS crops with object-fit: cover)."""
    scale = max(
        (GALLERY_CELL_W * THUMB_DPR) / img.width,
        (GALLERY_CELL_H * THUMB_DPR) / img.height,
    )
    return max(1, round(img.width * scale)), max(1, round(img.height * scale))


def generate_thumb(full_path, thumb_path):
    """Generate a gallery thumbnail covering the display cell at high DPR."""
    if not HAS_PILLOW:
        return
    with Image.open(full_path) as img:
        target_size = _thumb_target_size(img)
        if os.path.exists(thumb_path) and os.path.getmtime(thumb_path) >= os.path.getmtime(full_path):
            try:
                with Image.open(thumb_path) as existing:
                    if existing.size == target_size:
                        return  # thumbnail is up-to-date and correctly sized
            except OSError:
                pass
        thumb = img.resize(target_size, Image.LANCZOS)
        thumb.save(thumb_path, optimize=True, quality=85)
    print(f"   🖼  Generated thumbnail: {thumb_path}")


def generate_favicon_assets(img_dir, out_dir):
    """Generate favicon assets from the logo image."""
    if not HAS_PILLOW:
        return

    source_path = os.path.join(img_dir, "logo-transparent.png")
    png_path = os.path.join(out_dir, "favicon.png")
    ico_path = os.path.join(out_dir, "favicon.ico")

    if not os.path.exists(source_path):
        print(f"   ⚠  Favicon source not found: {source_path}")
        return

    source_mtime = os.path.getmtime(source_path)
    if (
        os.path.exists(png_path)
        and os.path.exists(ico_path)
        and os.path.getmtime(png_path) >= source_mtime
        and os.path.getmtime(ico_path) >= source_mtime
    ):
        return

    logo = Image.open(source_path).convert("RGBA")
    canvas_size = 512
    fitted = ImageOps.contain(logo, (canvas_size, canvas_size), Image.LANCZOS)
    canvas = Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
    offset = ((canvas_size - fitted.width) // 2, (canvas_size - fitted.height) // 2)
    canvas.paste(fitted, offset, fitted)
    canvas.save(png_path, optimize=True)
    canvas.save(ico_path, format="ICO", sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print(f"   🖼  Generated favicon assets: {png_path}, {ico_path}")


def process_content_images(content, img_dir):
    """Generate thumbnails for -thumb references and add loading='lazy' to all img tags."""

    def replace_img(match):
        tag = match.group(0)

        # Extract src attribute
        src_match = re.search(r'src="([^"]+)"', tag)
        if src_match:
            src = src_match.group(1)

            # Generate thumbnail if src points to a -thumb file
            if src.endswith('-thumb.jpg'):
                # Derive full image path: strip '-thumb' from the basename
                full_src = src[:-len('-thumb.jpg')] + '.jpg'
                full_path = os.path.join(img_dir, os.path.basename(full_src))
                thumb_path = os.path.join(img_dir, os.path.basename(src))
                if os.path.exists(full_path):
                    generate_thumb(full_path, thumb_path)
                else:
                    print(f"   ⚠  Full image not found: {full_path} (referenced from {src})")

        # Add loading="lazy" if not already present
        if 'loading=' not in tag:
            tag = tag.replace('<img', '<img loading="lazy"')

        return tag

    return re.sub(r'<img[^>]+>', replace_img, content)


# ── JSON-LD Structured Data ────────────────────────────────────────────────

def generate_json_ld(page_id, lang, title, description, canonical_url, base_url, home_url):
    """Generate JSON-LD structured data block for the page."""
    org_names = {
        "cs": "Varhany Mlnařík / Smartorgan",
        "en": "Mlnarik Organ / Smartorgan",
        "de": "Mlnarik Organ / Smartorgan",
        "nl": "Mlnarik Organ / Smartorgan",
        "it": "Mlnarik Organ / Smartorgan",
        "pl": "Mlnarik Organ / Smartorgan",
    }
    org_name = org_names.get(lang, "Smartorgan")

    breadcrumb_home = {
        "cs": "Domů",
        "en": "Home",
        "de": "Startseite",
        "nl": "Home",
        "it": "Home",
        "pl": "Strona główna",
    }
    breadcrumb_items = [
        {"@type": "ListItem", "position": 1, "name": breadcrumb_home.get(lang, "Home"), "item": home_url}
    ]

    page_names = {
        "index":     ("Domů", "Home", "Startseite", "Home", "Home", "Strona główna"),
        "keyboards": ("Klaviatury", "Keyboards", "Keyboards", "Keyboards", "Tastiere", "Klawiatury"),
        "midi":      ("MIDI moduly", "MIDI Modules", "MIDI-Module", "MIDI-modules", "Moduli MIDI", "Moduły MIDI"),
        "organ":     ("Varhany", "Organs", "Orgeln", "Orgels", "Organi", "Organy"),
        "cecilia":   ("Cecilia", "Cecilia", "Cecilia", "Cecilia", "Cecilia", "Cecilia"),
        "tabula-magna": ("Tabula Magna", "Tabula Magna", "Tabula Magna", "Tabula Magna", "Tabula Magna", "Tabula Magna"),
        "services":  ("Služby", "Services", "Dienstleistungen", "Diensten", "Servizi", "Usługi"),
        "about":     ("O mně", "About", "Über mich", "Over mij", "Chi sono", "O mnie"),
        "contact":   ("Kontakt", "Contact", "Kontakt", "Contact", "Contatti", "Kontakt"),
    }

    lang_idx = {"cs": 0, "en": 1, "de": 2, "nl": 3, "it": 4, "pl": 5}
    idx = lang_idx.get(lang, 1)
    if page_id in page_names and page_id != "index":
        breadcrumb_items.append({
            "@type": "ListItem", "position": 2,
            "name": page_names[page_id][idx],
            "item": canonical_url
        })

    graph = [
        {
            "@context": "https://schema.org",
            "@type": "Organization",
            "@id": f"{base_url}/#organization",
            "name": org_name,
            "url": home_url,
            "description": description,
            "contactPoint": {
                "@type": "ContactPoint",
                "contactType": "customer service",
                "availableLanguage": ["Czech", "English", "German", "Dutch", "Italian", "Polish"]
            }
        },
        {
            "@context": "https://schema.org",
            "@type": "WebSite",
            "@id": f"{base_url}/#website",
            "url": home_url,
            "name": org_name,
            "description": description,
            "publisher": {"@id": f"{base_url}/#organization"}
        },
        {
            "@context": "https://schema.org",
            "@type": "BreadcrumbList",
            "@id": f"{canonical_url}#breadcrumb",
            "itemListElement": breadcrumb_items
        }
    ]

    # Add Product schema for product pages
    product_names = {
        "keyboards": {
            "cs": "Kinetická varhanní klaviatura",
            "en": "Kinetic Organ Keyboard",
            "de": "Kinetisches Orgelkeyboard",
            "nl": "Kinetisch orgelkeyboard",
            "it": "Tastiera organo cinetica",
            "pl": "Kinetyczna klawiatura organowa",
        },
        "midi": {
            "cs": "MIDI moduly pro digitální varhany",
            "en": "MIDI Modules for Digital Organs",
            "de": "MIDI-Module für digitale Orgeln",
            "nl": "MIDI-modules voor digitale orgels",
            "it": "Moduli MIDI per organi digitali",
            "pl": "Moduły MIDI do organów cyfrowych",
        },
        "tabula-magna": {
            "cs": "Tabula Magna — MIDI jednotka rejstříkových tabů pro Hauptwerk",
            "en": "Tabula Magna — MIDI Stop-Tab Unit for Hauptwerk",
            "de": "Tabula Magna — MIDI-Registertab-Einheit für Hauptwerk",
            "nl": "Tabula Magna — MIDI-registertab-eenheid voor Hauptwerk",
            "it": "Tabula Magna — unità MIDI per placchette di registro per Hauptwerk",
            "pl": "Tabula Magna — jednostka MIDI do płytek rejestrowych dla Hauptwerk",
        },
    }

    # Product images
    product_images = {
        "keyboards": "https://smartorgan.cz/img/keyboard-view1.jpg",
        "midi": "https://smartorgan.cz/img/MIDI-module.jpg",
        "tabula-magna": "https://smartorgan.cz/img/tabula-magna-main.jpg",
    }

    # Price data for product pages
    product_prices = {
        "keyboards": {
            "cs": {"price": 44000, "currency": "CZK"},
            "en": {"price": 1820, "currency": "EUR"},
            "de": {"price": 1820, "currency": "EUR"},
            "nl": {"price": 1820, "currency": "EUR"},
            "it": {"price": 1820, "currency": "EUR"},
            "pl": {"price": 1820, "currency": "EUR"},
        },
        "midi": {
            "cs": {"low_price": 1700, "high_price": 2300, "currency": "CZK", "count": 5},
            "en": {"low_price": 70, "high_price": 95, "currency": "EUR", "count": 5},
            "de": {"low_price": 70, "high_price": 95, "currency": "EUR", "count": 5},
            "nl": {"low_price": 70, "high_price": 95, "currency": "EUR", "count": 5},
            "it": {"low_price": 70, "high_price": 95, "currency": "EUR", "count": 5},
            "pl": {"low_price": 70, "high_price": 95, "currency": "EUR", "count": 5},
        },
    }

    if page_id in product_names:
        product_name = product_names[page_id].get(lang, product_names[page_id]["en"])
        product_entry = {
            "@context": "https://schema.org",
            "@type": "Product",
            "name": product_name,
            "description": description,
            "image": product_images.get(page_id),
            "url": canonical_url,
        }
        price_info = product_prices.get(page_id, {}).get(lang, {})
        if page_id == "keyboards":
            product_entry["offers"] = {
                "@type": "Offer",
                "price": price_info["price"],
                "priceCurrency": price_info["currency"],
                "availability": "https://schema.org/InStock",
                "url": canonical_url,
            }
        elif page_id == "midi":
            product_entry["offers"] = {
                "@type": "AggregateOffer",
                "lowPrice": price_info["low_price"],
                "highPrice": price_info["high_price"],
                "priceCurrency": price_info["currency"],
                "offerCount": price_info["count"],
                "availability": "https://schema.org/InStock",
            }
        graph.append(product_entry)

    return json.dumps(graph, indent=2, ensure_ascii=False)


# ── Pages ──────────────────────────────────────────────────────────────────

PAGES = [
    # ── Czech pages (default language for .cz domain) ──
    ("cs/index.html", "cs",
     "Varhany Mlnařík | Digitální varhany, klaviatury a MIDI moduly pro Hauptwerk",
     "Domů",
     "index",
     "digitální varhany, varhany, cvičení, MIDI, MIDI elektronika, MIDI desky, MIDI DIY, pedálnice, hrací stoly, hauptwerk, grandorgue, opravy varhan, ladění, varhanní klaviatura",
     "Výroba digitálních varhan, MIDI modulů, MIDI desek a unikátních kinetických klaviatur s Druckpunktem. Pedálnice, hrací stoly, cvičné varhany pro Hauptwerk a GrandOrgue. MIDI elektronika pro profesionály i MIDI DIY."),

    ("cs/keyboards.html", "cs",
     "Varhanní klaviatury s kinetickým projevem | MIDI klaviatury pro Hauptwerk",
     "Varhanní klaviatury",
     "keyboards",
     "varhanní klaviatura, kinetická klaviatura, Druckpunkt, MIDI klaviatura, varhanní manuál, hall senzory, hauptwerk klaviatura, MIDI elektronika, MIDI DIY",
     "Mechanické varhanní klaviatury s nastavitelným Druckpunktem a kinetickým projevem. 61 kláves, dřevěné klávesy, hliníkový rám, MIDI elektronika, MIDI výstup. Ideální pro Hauptwerk a digitální varhany."),

    ("cs/cecilia.html", "cs",
     "Cecilia — zvukový systém pro digitální varhany | MIDI expandér",
     "Zvukový systém Cecilia",
     "cecilia",
     "cecilia, MIDI, expandér, varhanní modul, zvukový modul, digitální varhany",
     "Cecilia — výkonný zvukový systém a MIDI expandér pro stavbu digitálních varhan. Ideální doplněk k Hauptwerk a GrandOrgue."),

    ("cs/tabula-magna.html", "cs",
     "Tabula Magna — MIDI jednotka rejstříkových tabů pro Hauptwerk | 40 rejstříkových tabů s LCD",
     "Tabula Magna",
     "tabula-magna",
     "tabula magna, MIDI jednotka rejstříkových tabů, rejstříkové taby, stop tabs, hauptwerk hardware, stolní varhanní kontroler, MIDI stop tab, varhanní rejstříky MIDI, hauptwerk konzole, virtuální varhany, VPO hardware",
     "Tabula Magna — samostatná MIDI jednotka rejstříkových tabů pro virtuální varhany a Hauptwerk. 40 fyzických rejstříkových tabů s barevnými LCD popisky, které sledují načtený sampl. Jeden USB kabel, žádný ovladač, konfigurace přímo z Hauptwerku."),

    ("cs/organ.html", "cs",
     "Digitální varhany na míru | Stavba, opravy, Hauptwerk konzole",
     "Varhany — díly i kompletní nástroje",
     "organ",
     "digitální varhany, varhany, cvičení, MIDI, MIDI elektronika, MIDI desky, pedálnice, hrací stoly, hauptwerk, grandorgue, opravy varhan, ladění, varhanní konzole",
     "Stavba digitálních varhan na míru, MIDI konzolí a pedálnic. Kompletní nástroje i jednotlivé díly včetně vlastní MIDI elektroniky. Specializace na Hauptwerk a samplové technologie."),

    ("cs/services.html", "cs",
     "Služby | Opravy digitálních varhan Viscount, Ahlborn, Johanus, Eminent",
     "Služby",
     "services",
     "digitální varhany, varhany, opravy digitálních varhan, opravy varhan, Viscount, Ahlborn, Johanus, Eminent, rekonstrukce varhan, MIDI, MIDI elektronika, MIDI desky, pedálnice, hrací stoly, hauptwerk, grandorgue, ladění, poradenství",
     "Opravy a rekonstrukce digitálních varhan Viscount, Ahlborn, Johanus, Eminent. Nabízíme ladění, poradenství při stavbě digitálních varhan a konzolí pro Hauptwerk. Servis MIDI modulů, MIDI elektroniky a klaviatur."),

    ("cs/contact.html", "cs",
     "Kontakt | Varhany Mlnařík — digitální varhany a MIDI",
     "Kontakt",
     "contact",
     "digitální varhany, varhany, MIDI, kontakt, jakub mlnařík, smartorgan",
     "Kontaktujte nás pro objednávky digitálních varhan, MIDI modulů, klaviatur nebo konzolí pro Hauptwerk."),

    ("cs/midi-modules.html", "cs",
     "MIDI moduly pro digitální varhany | Hall-Scanner64, Matrix-Scanner64 a další",
     "MIDI moduly",
     "midi",
     "MIDI moduly, MIDI elektronika, MIDI desky, MIDI DIY, Hall-Scanner64, Input-Module16, Matrix-Scanner64, Output-Module16, MIDI scanner, MIDI vstup, MIDI výstup, varhanní MIDI, hauptwerk MIDI",
     "MIDI moduly a MIDI elektronika pro stavbu digitálních varhan a DIY projektů: Hall-Scanner64, Input-Module16, Matrix-Scanner64, Output-Module16. MIDI desky s Wi-Fi konfigurací, USB-MIDI, High-Speed Analog MIDI Bus. Ideální pro Hauptwerk a vlastní MIDI projekty."),

    ("cs/about.html", "cs",
     "O mně | Jakub Mlnařík — digitální varhany a MIDI technologie",
     "O mně",
     "about",
     "varhany, digitální varhany, MIDI, MIDI desky, MIDI DIY, jakub mlnařík, smartorgan, hauptwerk",
     "Příběh za projektem Smartorgan — od varhanáře k vývoji MIDI modulů, MIDI desek a kinetických klaviatur pro digitální varhany, MIDI DIY a Hauptwerk."),

    # ── English pages ──
    ("en/index.html", "en",
     "Smartorgan | Digital Organs, Organ Keyboards & MIDI Modules for Hauptwerk",
     "Home",
     "index",
     "digital organ, MIDI, MIDI electronics, MIDI boards, MIDI DIY, pedalboards, consoles, hauptwerk, organ keyboard, MIDI modules, grandorgue",
     "Digital organs, organ keyboards with kinetic touch, and MIDI modules and MIDI electronics for Hauptwerk. Custom consoles, pedalboards, and practice organs for organ builders and MIDI DIY enthusiasts."),

    ("en/keyboards.html", "en",
     "Organ MIDI Keyboards with Kinetic Touch & Druckpunkt | Hauptwerk Console Keyboards",
     "Organ Keyboards",
     "keyboards",
     "organ MIDI keyboard, kinetic keyboard Druckpunkt, organ keyboard touch, Hauptwerk keyboard, MIDI keyboard weighted, mechanical organ keyboard, organ console keyboard, organ manual MIDI, MIDI electronics, MIDI DIY",
     "Custom mechanical organ MIDI keyboards with authentic Druckpunkt touch and kinetic inertial response. 61 wooden keys, hall sensors, MIDI electronics, MIDI output. Perfect for Hauptwerk consoles, digital organs, and organ keyboard players seeking professional feel."),

    ("en/cecilia.html", "en",
     "Cecilia — Sound System for Digital Organs | MIDI Expander & Organ Module",
     "Organ sound system Cecilia",
     "cecilia",
     "cecilia, MIDI, expander, organ module, organ unit, sound engine, digital organ sound",
     "Cecilia — a powerful sound system and MIDI expander for building digital organs. A perfect companion for Hauptwerk and GrandOrgue setups."),

    ("en/tabula-magna.html", "en",
     "Tabula Magna — MIDI Stop-Tab Unit for Hauptwerk | 40 Labelled Stop Tabs",
     "Tabula Magna",
     "tabula-magna",
     "tabula magna, MIDI stop-tab unit, stop tabs, hauptwerk hardware, table top organ controller, hauptwerk console, organ stop controller, lighted rocker tabs, virtual pipe organ hardware, hauptwerk midi controller",
     "Tabula Magna — a standalone MIDI stop-tab unit and table-top organ controller for Hauptwerk. 40 physical stop tabs with colour LCD labels that follow the loaded sample set. One USB cable, no driver, configured from Hauptwerk itself."),

    ("en/organ.html", "en",
     "Digital Organs & MIDI Consoles for Hauptwerk | Custom Organ Building",
     "Organs — parts and complete instruments",
     "organ",
     "digital organ, MIDI, MIDI electronics, MIDI boards, pedalboards, consoles, hauptwerk, grandorgue, organ console, custom organ",
     "Custom digital organs, MIDI consoles, and pedalboards for Hauptwerk. Complete instruments and individual components including custom MIDI electronics. Sampling technology for authentic pipe organ sound."),

    ("en/services.html", "en",
     "Services | Organ Repair, Maintenance & Consulting for Digital Organs",
     "Services",
     "services",
     "organ repair, organ maintenance, digital organ service, hauptwerk consulting, MIDI console service, MIDI electronics, MIDI boards",
     "Organ repair, tuning, maintenance, and consulting for digital organ projects. Specialized in Hauptwerk consoles, MIDI electronics, MIDI boards, and organ keyboard installations."),

    ("en/contact.html", "en",
     "Contact | Mlnarik Organ — Digital Organs, Keyboards & MIDI Modules",
     "Contact",
     "contact",
     "digital organ, MIDI, pedalboards, consoles, hauptwerk, contact, organ builder",
     "Get in touch for custom digital organs, organ keyboards, MIDI modules, or Hauptwerk console projects. We provide material and technical support."),

    ("en/midi-modules.html", "en",
     "MIDI Modules for Organ Keyboards & Hauptwerk Consoles | Hall-Scanner64, Matrix-Scanner64",
     "MIDI Modules",
     "midi",
     "MIDI modules organ, MIDI electronics, MIDI boards, MIDI DIY, MIDI scanner, Hall-Scanner64, Input-Module16, Matrix-Scanner64, Output-Module16, organ MIDI keyboard, Hauptwerk MIDI, organ console MIDI, organ keyboard controller",
     "Professional MIDI modules and MIDI electronics for digital organ consoles, keyboards, and DIY projects. Hall-Scanner64, Matrix-Scanner64, Input/Output modules. MIDI boards with USB-MIDI, analog MIDI, Wi-Fi setup. Essential for custom organ console building and MIDI DIY."),

    ("en/about.html", "en",
     "About | Jakub Mlnarik — Digital Organs, MIDI Technology & Organ Building",
     "About — my story",
     "about",
     "organ building, MIDI, MIDI boards, MIDI DIY, Cecilia, smartorgan, jakub mlnarik, digital organ, hauptwerk",
     "The story behind Smartorgan — from organ builder to MIDI module developer, MIDI board designer, and kinetic keyboard creator for digital organs, MIDI DIY, and Hauptwerk."),

    # ── German pages ──
    ("de/index.html", "de",
     "Smartorgan | Digitale Orgeln, Orgelkeyboards & MIDI-Module für Hauptwerk",
     "Startseite",
     "index",
     "digitale Orgel, MIDI, MIDI-Elektronik, MIDI-Platinen, MIDI DIY, Pedalboards, Spieltische, Hauptwerk, Orgelkeyboard, MIDI-Module, GrandOrgue",
     "Digitale Orgeln, Orgelkeyboards mit kinetischer Ansprache und MIDI-Module und MIDI-Elektronik für Hauptwerk. Kundenspezifische Spieltische, Pedalboards und Übungsorgeln für Orgelbauer und MIDI-DIY-Enthusiasten."),

    ("de/keyboards.html", "de",
     "Orgelkeyboards mit kinetischer Ansprache | MIDI-Keyboards für Hauptwerk & digitale Orgeln",
     "Orgelkeyboards",
     "keyboards",
     "Orgelkeyboard, kinetisches Keyboard, Druckpunkt, MIDI-Keyboard, Orgelmanual, Hall-Sensoren, Hauptwerk-Keyboard, digitales Orgelkeyboard, MIDI-Elektronik, MIDI DIY",
     "Mechanische Orgelkeyboards mit einstellbarem Druckpunkt und kinetischem Gefühl. 61 Tasten, Holztasten, Aluminiumrahmen, MIDI-Elektronik, MIDI-Ausgang. Perfekt für Hauptwerk und digitale Orgelspieltische."),

    ("de/cecilia.html", "de",
     "Cecilia — Klangsystem für digitale Orgeln | MIDI-Expander & Orgelmodul",
     "Orgelklangsystem Cecilia",
     "cecilia",
     "Cecilia, MIDI, Expander, Orgelmodul, Orgeleinheit, Klangengine, digitaler Orgelklang",
     "Cecilia — ein leistungsstarkes Klangsystem und MIDI-Expander für den Bau digitaler Orgeln. Ein perfekter Begleiter für Hauptwerk- und GrandOrgue-Setups."),

    ("de/tabula-magna.html", "de",
     "Tabula Magna — MIDI-Registertab-Einheit für Hauptwerk | 40 beschriftete Registertabs",
     "Tabula Magna",
     "tabula-magna",
     "tabula magna, MIDI-Registertab-Einheit, Registertabs, Hauptwerk Hardware, Tisch-Orgelcontroller, Hauptwerk Spieltisch, Orgel-Registercontroller, virtuelle Pfeifenorgel Hardware, Hauptwerk MIDI Controller",
     "Tabula Magna — eigenständige MIDI-Registertab-Einheit und Tisch-Orgelcontroller für Hauptwerk. 40 physische Registertabs mit farbigen LCD-Beschriftungen, die dem geladenen Sampleset folgen. Ein USB-Kabel, kein Treiber, Konfiguration direkt aus Hauptwerk."),

    ("de/organ.html", "de",
     "Digitale Orgeln & MIDI-Spieltische für Hauptwerk | Kundenspezifischer Orgelbau",
     "Orgeln — Teile und komplette Instrumente",
     "organ",
     "digitale Orgel, MIDI, MIDI-Elektronik, MIDI-Platinen, Pedalboards, Spieltische, Hauptwerk, GrandOrgue, Orgelspieltisch, kundenspezifische Orgel",
     "Kundenspezifische digitale Orgeln, MIDI-Spieltische und Pedalboards für Hauptwerk. Komplette Instrumente und Einzelkomponenten inklusive kundenspezifischer MIDI-Elektronik. Sampling-Technologie für authentischen Pfeifenorgelklang."),

    ("de/services.html", "de",
     "Dienstleistungen | Orgelreparatur, Wartung & Beratung für digitale Orgeln",
     "Dienstleistungen",
     "services",
     "Orgelreparatur, Orgelwartung, digitaler Orgelservice, Hauptwerk-Beratung, MIDI-Spieltisch-Service, MIDI-Elektronik, MIDI-Platinen",
     "Orgelreparatur, Stimmung, Wartung und Beratung für digitale Orgelprojekte. Spezialisiert auf Hauptwerk-Spieltische, MIDI-Elektronik, MIDI-Platinen und Orgelkeyboard-Installationen."),

    ("de/contact.html", "de",
     "Kontakt | Mlnarik Organ — Digitale Orgeln, Keyboards & MIDI-Module",
     "Kontakt",
     "contact",
     "digitale Orgel, MIDI, Pedalboards, Spieltische, Hauptwerk, Kontakt, Orgelbauer",
     "Nehmen Sie Kontakt auf für kundenspezifische digitale Orgeln, Orgelkeyboards, MIDI-Module oder Hauptwerk-Spieltischprojekte. Wir bieten materielle und technische Unterstützung."),

    ("de/midi-modules.html", "de",
     "MIDI-Module für digitale Orgeln | Hall-Scanner64, Matrix-Scanner64 & mehr",
     "MIDI-Module",
     "midi",
     "MIDI-Module, MIDI-Elektronik, MIDI-Platinen, MIDI DIY, Hall-Scanner64, Input-Module16, Matrix-Scanner64, Output-Module16, MIDI-Scanner, MIDI-Eingang, MIDI-Ausgang, Orgel-MIDI, Hauptwerk-MIDI",
     "MIDI-Module und MIDI-Elektronik für den Bau digitaler Orgeln und DIY-Projekte: Hall-Scanner64, Input-Module16, Matrix-Scanner64, Output-Module16. MIDI-Platinen mit Wi-Fi-Konfiguration, USB-MIDI, High-Speed Analog MIDI Bus. Ideal für Hauptwerk und eigene MIDI-Projekte."),

    ("de/about.html", "de",
     "Über mich | Jakub Mlnarik — Digitale Orgeln, MIDI-Technologie & Orgelbau",
     "Über mich — meine Geschichte",
     "about",
     "Orgelbau, MIDI, MIDI-Platinen, MIDI DIY, Cecilia, Smartorgan, Jakub Mlnarik, digitale Orgel, Hauptwerk",
     "Die Geschichte hinter Smartorgan — vom Orgelbauer zum MIDI-Modul-Entwickler, MIDI-Platinen-Designer und Designer kinetischer Keyboards für digitale Orgeln, MIDI DIY und Hauptwerk."),

    # ── Dutch pages ──
    ("nl/index.html", "nl",
     "Smartorgan | Digitale orgels, Orgelkeyboards & MIDI-modules voor Hauptwerk",
     "Home",
     "index",
     "digitaal orgel, MIDI, MIDI-elektronica, MIDI-boards, MIDI DIY, pedaalborden, speeltafels, Hauptwerk, orgelkeyboard, MIDI-modules, GrandOrgue",
     "Digitale orgels, orgelkeyboards met kinetische aanslag en MIDI-modules en MIDI-elektronica voor Hauptwerk. Op maat gemaakte speeltafels, pedaalborden en oefenorgels voor orgelbouwers en MIDI-DIY-liefhebbers."),

    ("nl/keyboards.html", "nl",
     "Orgelkeyboards met kinetische aanslag | MIDI-keyboards voor Hauptwerk & digitale orgels",
     "Orgelkeyboards",
     "keyboards",
     "orgelkeyboard, kinetisch keyboard, Druckpunkt, MIDI-keyboard, orgelmanuaal, Hall-sensoren, Hauptwerk-keyboard, digitaal orgelkeyboard, MIDI-elektronica, MIDI DIY",
     "Mechanische orgelkeyboards met instelbare Druckpunkt en kinetisch gevoel. 61 toetsen, houten toetsen, aluminium frame, MIDI-elektronica, MIDI-uitgang. Perfect voor Hauptwerk en digitale orgelspeeltafels."),

    ("nl/cecilia.html", "nl",
     "Cecilia — Geluidssysteem voor digitale orgels | MIDI-expander & orgelmodule",
     "Orgelgeluidssysteem Cecilia",
     "cecilia",
     "Cecilia, MIDI, expander, orgelmodule, orgeleenheid, geluidsengine, digitale orgelgeluid",
     "Cecilia — een krachtig geluidssysteem en MIDI-expander voor het bouwen van digitale orgels. Een perfecte aanvulling voor Hauptwerk- en GrandOrgue-opstellingen."),

    ("nl/tabula-magna.html", "nl",
     "Tabula Magna — MIDI-registertab-eenheid voor Hauptwerk | 40 gelabelde registertabs",
     "Tabula Magna",
     "tabula-magna",
     "tabula magna, MIDI-registertab-eenheid, registertabs, Hauptwerk hardware, tafelorgelcontroller, Hauptwerk speeltafel, orgelregistercontroller, virtueel pijporgel hardware, Hauptwerk MIDI controller",
     "Tabula Magna — zelfstandige MIDI-registertab-eenheid en tafelorgelcontroller voor Hauptwerk. 40 fysieke registertabs met kleurrijke LCD-labels die het geladen sampleset volgen. Eén USB-kabel, geen driver, geconfigureerd vanuit Hauptwerk zelf."),

    ("nl/organ.html", "nl",
     "Digitale orgels & MIDI-speeltafels voor Hauptwerk | Op maat gemaakt orgelbouw",
     "Orgels — onderdelen en complete instrumenten",
     "organ",
     "digitaal orgel, MIDI, MIDI-elektronica, MIDI-boards, pedaalborden, speeltafels, Hauptwerk, GrandOrgue, orgelspeeltafel, op maat gemaakt orgel",
     "Op maat gemaakte digitale orgels, MIDI-speeltafels en pedaalborden voor Hauptwerk. Complete instrumenten en losse componenten inclusief op maat gemaakte MIDI-elektronica. Sampling-technologie voor authentiek pijporgelgeluid."),

    ("nl/services.html", "nl",
     "Diensten | Orgelreparatie, onderhoud & advies voor digitale orgels",
     "Diensten",
     "services",
     "orgelreparatie, orgelonderhoud, digitale orgelservice, Hauptwerk-advies, MIDI-speeltafel-service, MIDI-elektronica, MIDI-boards",
     "Orgelreparatie, stemming, onderhoud en advies voor digitale orgelprojecten. Gespecialiseerd in Hauptwerk-speeltafels, MIDI-elektronica, MIDI-boards en orgelkeyboard-installaties."),

    ("nl/contact.html", "nl",
     "Contact | Mlnarik Organ — Digitale orgels, Keyboards & MIDI-modules",
     "Contact",
     "contact",
     "digitaal orgel, MIDI, pedaalborden, speeltafels, Hauptwerk, contact, orgelbouwer",
     "Neem contact op voor op maat gemaakte digitale orgels, orgelkeyboards, MIDI-modules of Hauptwerk-speeltafelprojecten. Wij bieden materiële en technische ondersteuning."),

    ("nl/midi-modules.html", "nl",
     "MIDI-modules voor digitale orgels | Hall-Scanner64, Matrix-Scanner64 & meer",
     "MIDI-modules",
     "midi",
     "MIDI-modules, MIDI-elektronica, MIDI-boards, MIDI DIY, Hall-Scanner64, Input-Module16, Matrix-Scanner64, Output-Module16, MIDI-scanner, MIDI-ingang, MIDI-uitgang, orgel-MIDI, Hauptwerk-MIDI",
     "MIDI-modules en MIDI-elektronica voor het bouwen van digitale orgels en DIY-projecten: Hall-Scanner64, Input-Module16, Matrix-Scanner64, Output-Module16. MIDI-boards met Wi-Fi-configuratie, USB-MIDI, High-Speed Analog MIDI Bus. Ideaal voor Hauptwerk en eigen MIDI-projecten."),

    ("nl/about.html", "nl",
     "Over mij | Jakub Mlnarik — Digitale orgels, MIDI-technologie & orgelbouw",
     "Over mij — mijn verhaal",
     "about",
     "orgelbouw, MIDI, MIDI-boards, MIDI DIY, Cecilia, Smartorgan, Jakub Mlnarik, digitale orgel, Hauptwerk",
     "Het verhaal achter Smartorgan — van orgelbouwer tot MIDI-module-ontwikkelaar, MIDI-board-ontwerper en ontwerper van kinetische keyboards voor digitale orgels, MIDI DIY en Hauptwerk."),

    # ── Italian pages ──
    ("it/index.html", "it",
     "Smartorgan | Organi digitali, tastiere per organo e moduli MIDI per Hauptwerk",
     "Home",
     "index",
     "organo digitale, MIDI, elettronica MIDI, schede MIDI, MIDI fai-da-te, pedaletti, consolle, Hauptwerk, tastiera per organo, moduli MIDI, GrandOrgue",
     "Organi digitali, tastiere per organo con tocco cinetico e moduli MIDI ed elettronica MIDI per Hauptwerk. Consolle su misura, pedaletti e organi da studio per costruttori di organi e appassionati di MIDI fai-da-te."),

    ("it/keyboards.html", "it",
     "Tastiere per organo con tocco cinetico e Druckpunkt | Tastiere per consolle Hauptwerk",
     "Tastiere per organo",
     "keyboards",
     "tastiera MIDI per organo, tastiera cinetica Druckpunkt, tocco tastiera organo, tastiera Hauptwerk, tastiera MIDI pesata, tastiera organo meccanica, tastiera consolle organo, manuale organo MIDI, elettronica MIDI, MIDI fai-da-te",
     "Tastiere MIDI per organo meccaniche su misura con autentico tocco Druckpunkt e risposta inerziale cinetica. 61 tasti in legno, sensori Hall, elettronica MIDI, uscita MIDI. Perfette per consolle Hauptwerk, organi digitali e organisti che cercano una sensazione professionale."),

    ("it/cecilia.html", "it",
     "Cecilia — sistema sonoro per organi digitali | Expander MIDI e modulo organo",
     "Sistema sonoro per organo Cecilia",
     "cecilia",
     "cecilia, MIDI, expander, modulo organo, unità organo, motore sonoro, suono organo digitale",
     "Cecilia — un potente sistema sonoro ed expander MIDI per la costruzione di organi digitali. Un complemento perfetto per installazioni Hauptwerk e GrandOrgue."),

    ("it/tabula-magna.html", "it",
     "Tabula Magna — unità MIDI per placchette di registro per Hauptwerk | 40 placchette etichettate",
     "Tabula Magna",
     "tabula-magna",
     "tabula magna, unità MIDI placchette di registro, placchette di registro, hardware Hauptwerk, controller organo da tavolo, consolle Hauptwerk, controller registri organo, placchette a bilanciere illuminate, hardware organo a canne virtuale, controller MIDI Hauptwerk",
     "Tabula Magna — unità autonoma di placchette di registro MIDI e controller per organo da tavolo per Hauptwerk. 40 placchette di registro fisiche con etichette LCD a colori che seguono il set di campioni caricato. Un solo cavo USB, nessun driver, configurata da Hauptwerk stesso."),

    ("it/organ.html", "it",
     "Organi digitali e consolle MIDI per Hauptwerk | Costruzione di organi su misura",
     "Organi — parti e strumenti completi",
     "organ",
     "organo digitale, MIDI, elettronica MIDI, schede MIDI, pedaletti, consolle, Hauptwerk, GrandOrgue, consolle organo, organo su misura",
     "Organi digitali, consolle MIDI e pedaletti su misura per Hauptwerk. Strumenti completi e singoli componenti, compresa elettronica MIDI personalizzata. Tecnologia di campionamento per un autentico suono di organo a canne."),

    ("it/services.html", "it",
     "Servizi | Riparazione, manutenzione e consulenza per organi digitali",
     "Servizi",
     "services",
     "riparazione organo, manutenzione organo, servizio organo digitale, consulenza Hauptwerk, servizio consolle MIDI, elettronica MIDI, schede MIDI",
     "Riparazione, accordatura, manutenzione e consulenza per progetti di organi digitali. Specializzati in consolle Hauptwerk, elettronica MIDI, schede MIDI e installazione di tastiere per organo."),

    ("it/contact.html", "it",
     "Contatti | Mlnarik Organ — organi digitali, tastiere e moduli MIDI",
     "Contatti",
     "contact",
     "organo digitale, MIDI, pedaletti, consolle, Hauptwerk, contatti, costruttore di organi",
     "Contattateci per organi digitali su misura, tastiere per organo, moduli MIDI o progetti di consolle Hauptwerk. Offriamo supporto materiale e tecnico."),

    ("it/midi-modules.html", "it",
     "Moduli MIDI per organi digitali | Hall-Scanner64, Matrix-Scanner64 e altri",
     "Moduli MIDI",
     "midi",
     "moduli MIDI organo, elettronica MIDI, schede MIDI, MIDI fai-da-te, scanner MIDI, Hall-Scanner64, Input-Module16, Matrix-Scanner64, Output-Module16, tastiera MIDI organo, Hauptwerk MIDI, consolle organo MIDI, controller tastiera organo",
     "Moduli MIDI ed elettronica MIDI professionali per consolle di organi digitali, tastiere e progetti fai-da-te. Hall-Scanner64, Matrix-Scanner64, moduli Input/Output. Schede MIDI con USB-MIDI, MIDI analogico, configurazione Wi-Fi. Essenziali per la costruzione di consolle organo personalizzate e MIDI fai-da-te."),

    ("it/about.html", "it",
     "Chi sono | Jakub Mlnarik — organi digitali, tecnologia MIDI e costruzione di organi",
     "Chi sono — la mia storia",
     "about",
     "costruzione di organi, MIDI, schede MIDI, MIDI fai-da-te, Cecilia, Smartorgan, Jakub Mlnarik, organo digitale, Hauptwerk",
     "La storia dietro Smartorgan — da costruttore di organi a sviluppatore di moduli MIDI, progettista di schede MIDI e creatore di tastiere cinetiche per organi digitali, MIDI fai-da-te e Hauptwerk."),

    # ── Polish pages ──
    ("pl/index.html", "pl",
     "Smartorgan | Organy cyfrowe, klawiatury organowe i moduły MIDI dla Hauptwerk",
     "Strona główna",
     "index",
     "organy cyfrowe, MIDI, elektronika MIDI, płytki MIDI, MIDI DIY, pedały, konsole, Hauptwerk, klawiatura organowa, moduły MIDI, GrandOrgue",
     "Organy cyfrowe, klawiatury organowe z kinetycznym sposobem gry oraz moduły MIDI i elektronika MIDI dla Hauptwerk. Konsole na zamówienie, pedały i organy do ćwiczeń dla budowniczych organów i pasjonatów MIDI DIY."),

    ("pl/keyboards.html", "pl",
     "Klawiatury organowe z kinetycznym sposobem gry i Druckpunktem | Klawiatury do konsoli Hauptwerk",
     "Klawiatury organowe",
     "keyboards",
     "klawiatura MIDI organowa, klawiatura kinetyczna Druckpunkt, sposób gry klawiatury organowej, klawiatura Hauptwerk, klawiatura MIDI ważona, mechaniczna klawiatura organowa, klawiatura konsoli organowej, manuał organowy MIDI, elektronika MIDI, MIDI DIY",
     "Mechaniczne klawiatury MIDI do organów na zamówienie z autentycznym sposobem gry Druckpunkt i kinetyczną odpowiedzią inercyjną. 61 drewnianych klawiszy, czujniki Halla, elektronika MIDI, wyjście MIDI. Idealne do konsoli Hauptwerk, organów cyfrowych i dla organistów szukających profesjonalnego odczucia."),

    ("pl/cecilia.html", "pl",
     "Cecilia — system dźwiękowy do organów cyfrowych | Expander MIDI i moduł organowy",
     "System dźwiękowy organów Cecilia",
     "cecilia",
     "cecilia, MIDI, expander, moduł organowy, jednostka organowa, silnik dźwięku, dźwięk organów cyfrowych",
     "Cecilia — potężny system dźwiękowy i expander MIDI do budowy organów cyfrowych. Doskonałe uzupełnienie zestawów Hauptwerk i GrandOrgue."),

    ("pl/tabula-magna.html", "pl",
     "Tabula Magna — jednostka MIDI do płytek rejestrowych dla Hauptwerk | 40 oznaczonych płytek",
     "Tabula Magna",
     "tabula-magna",
     "tabula magna, jednostka MIDI płytek rejestrowych, płytki rejestrowe, hardware Hauptwerk, kontroler organowy na biurko, konsola Hauptwerk, kontroler rejestrów organowych, podświetlane płytki rejestrowe, hardware wirtualnych organów piszczałkowych, kontroler MIDI Hauptwerk",
     "Tabula Magna — samodzielna jednostka MIDI płytek rejestrowych i kontroler organowy na biurko dla Hauptwerk. 40 fizycznych płytek rejestrowych z kolorowymi etykietami LCD, które podążają za załadowanym zestawem sampli. Jeden kabel USB, bez sterownika, konfiguracja bezpośrednio z Hauptwerk."),

    ("pl/organ.html", "pl",
     "Organy cyfrowe i konsole MIDI dla Hauptwerk | Budowa organów na zamówienie",
     "Organy — części i kompletne instrumenty",
     "organ",
     "organy cyfrowe, MIDI, elektronika MIDI, płytki MIDI, pedały, konsole, Hauptwerk, GrandOrgue, konsola organowa, organy na zamówienie",
     "Organy cyfrowe, konsole MIDI i pedały na zamówienie dla Hauptwerk. Kompletne instrumenty i pojedyncze komponenty, w tym własna elektronika MIDI. Technologia samplingowa dla autentycznego dźwięku organów piszczałkowych."),

    ("pl/services.html", "pl",
     "Usługi | Naprawa, konserwacja i doradztwo dla organów cyfrowych",
     "Usługi",
     "services",
     "naprawa organów, konserwacja organów, serwis organów cyfrowych, doradztwo Hauptwerk, serwis konsoli MIDI, elektronika MIDI, płytki MIDI",
     "Naprawa, strojenie, konserwacja i doradztwo dla projektów organów cyfrowych. Specjalizacja w konsolach Hauptwerk, elektronice MIDI, płytkach MIDI i montażu klawiatur organowych."),

    ("pl/contact.html", "pl",
     "Kontakt | Mlnarik Organ — organy cyfrowe, klawiatury i moduły MIDI",
     "Kontakt",
     "contact",
     "organy cyfrowe, MIDI, pedały, konsole, Hauptwerk, kontakt, budowniczy organów",
     "Skontaktuj się z nami w sprawie organów cyfrowych na zamówienie, klawiatur organowych, modułów MIDI lub projektów konsoli Hauptwerk. Zapewniamy wsparcie materialne i techniczne."),

    ("pl/midi-modules.html", "pl",
     "Moduły MIDI do organów cyfrowych | Hall-Scanner64, Matrix-Scanner64 i inne",
     "Moduły MIDI",
     "midi",
     "moduły MIDI organy, elektronika MIDI, płytki MIDI, MIDI DIY, skaner MIDI, Hall-Scanner64, Input-Module16, Matrix-Scanner64, Output-Module16, klawiatura MIDI organowa, Hauptwerk MIDI, konsola organowa MIDI, kontroler klawiatury organowej",
     "Profesjonalne moduły MIDI i elektronika MIDI do konsoli organów cyfrowych, klawiatur i projektów DIY. Hall-Scanner64, Matrix-Scanner64, moduły Input/Output. Płytki MIDI z USB-MIDI, MIDI analogowym, konfiguracją Wi-Fi. Niezbędne do budowy własnych konsoli organowych i MIDI DIY."),

    ("pl/about.html", "pl",
     "O mnie | Jakub Mlnarik — organy cyfrowe, technologia MIDI i budowa organów",
     "O mnie — moja historia",
     "about",
     "budowa organów, MIDI, płytki MIDI, MIDI DIY, Cecilia, Smartorgan, Jakub Mlnarik, organy cyfrowe, Hauptwerk",
     "Historia stojąca za Smartorgan — od budowniczego organów do twórcy modułów MIDI, projektanta płytek MIDI i twórcy kinetycznych klawiatur do organów cyfrowych, MIDI DIY i Hauptwerk."),
]


LANG_CONFIG = {
    "cs": {
        "html_lang": "cs",
        "site_name": "Smartorgan / Varhany Mlnařík",
        "logo_alt": "Smartorgan — digitální varhany, klaviatury a MIDI moduly",
        "og_locale": "cs_CZ",
    },
    "en": {
        "html_lang": "en",
        "site_name": "Smartorgan / Mlnarik Organ",
        "logo_alt": "Smartorgan — digital organs, organ keyboards and MIDI modules",
        "og_locale": "en_US",
    },
    "de": {
        "html_lang": "de",
        "site_name": "Smartorgan / Mlnarik Organ",
        "logo_alt": "Smartorgan — digitale Orgeln, Orgelkeyboards und MIDI-Module",
        "og_locale": "de_DE",
    },
    "nl": {
        "html_lang": "nl",
        "site_name": "Smartorgan / Mlnarik Organ",
        "logo_alt": "Smartorgan — digitale orgels, orgelkeyboards en MIDI-modules",
        "og_locale": "nl_NL",
    },
    "it": {
        "html_lang": "it",
        "site_name": "Smartorgan / Mlnarik Organ",
        "logo_alt": "Smartorgan — organi digitali, tastiere per organo e moduli MIDI",
        "og_locale": "it_IT",
    },
    "pl": {
        "html_lang": "pl",
        "site_name": "Smartorgan / Mlnarik Organ",
        "logo_alt": "Smartorgan — organy cyfrowe, klawiatury organowe i moduły MIDI",
        "og_locale": "pl_PL",
    },
}

LANGS = ["cs", "en", "de", "nl", "it", "pl"]

PAGE_LABELS = {
    "cs": {
        "index": "Domů",
        "midi": "MIDI",
        "keyboards": "Klaviatury",
        "organ": "Varhany",
        "services": "Služby",
        "cecilia": "Cecilia",
        "tabula-magna": "Tabula Magna",
        "about": "O mně",
        "contact": "Kontakt",
    },
    "en": {
        "index": "Home",
        "midi": "MIDI",
        "keyboards": "Keyboards",
        "organ": "Organs",
        "services": "Services",
        "cecilia": "Cecilia",
        "tabula-magna": "Tabula Magna",
        "about": "About",
        "contact": "Contact",
    },
    "de": {
        "index": "Startseite",
        "midi": "MIDI",
        "keyboards": "Keyboards",
        "organ": "Orgeln",
        "services": "Dienstleistungen",
        "cecilia": "Cecilia",
        "tabula-magna": "Tabula Magna",
        "about": "Über mich",
        "contact": "Kontakt",
    },
    "nl": {
        "index": "Home",
        "midi": "MIDI",
        "keyboards": "Keyboards",
        "organ": "Orgels",
        "services": "Diensten",
        "cecilia": "Cecilia",
        "tabula-magna": "Tabula Magna",
        "about": "Over mij",
        "contact": "Contact",
    },
    "it": {
        "index": "Home",
        "midi": "MIDI",
        "keyboards": "Tastiere",
        "organ": "Organi",
        "services": "Servizi",
        "cecilia": "Cecilia",
        "tabula-magna": "Tabula Magna",
        "about": "Chi sono",
        "contact": "Contatti",
    },
    "pl": {
        "index": "Strona główna",
        "midi": "MIDI",
        "keyboards": "Klawiatury",
        "organ": "Organy",
        "services": "Usługi",
        "cecilia": "Cecilia",
        "tabula-magna": "Tabula Magna",
        "about": "O mnie",
        "contact": "Kontakt",
    },
}


def page_slug(source_filename):
    """Extract a clean page slug from a source path like 'cs/index.html'."""
    stem, _ext = os.path.splitext(source_filename)
    # Strip the language directory prefix to get the slug
    parts = stem.split(os.sep)
    return parts[-1]


def page_public_path(lang, filename, page_id):
    """Return the root-absolute public path for a page.

    Index pages use directory URLs (/, /en/, /de/, /nl/) so each language has
    exactly one canonical homepage URL, matching the form Google prefers over
    .../index.html. All other pages live at /{lang}/{slug}.html.
    """
    if page_id == "index":
        return "/" if lang == "cs" else f"/{lang}/"
    return f"/{lang}/{page_slug(filename)}.html"


def page_public_url(base_url, lang, filename, page_id):
    """Return the absolute public URL for a page in a given language."""
    return f"{base_url}{page_public_path(lang, filename, page_id)}"


def page_output_path(out_dir, lang, filename, page_id):
    """Return the output file path for a page in a given language.
    
    All pages go into {out_dir}/{lang}/{slug}.html (clean folder-based URLs).
    Czech index is additionally copied to root index.html for .cz domain SEO.
    """
    slug = page_slug(filename)
    return os.path.join(out_dir, lang, f"{slug}.html")


def relative_url(from_path, to_path):
    """Return a relative URL from one generated file to another."""
    from_dir = os.path.dirname(from_path) or "."
    rel = os.path.relpath(to_path, start=from_dir)
    return rel.replace(os.sep, "/")


def rewrite_content_links(content, current_out_path, source_output_paths):
    """Rewrite page links and asset URLs inside content snippets."""
    current_dir = os.path.dirname(current_out_path) or "."
    for source_filename, target_path in sorted(source_output_paths.items(), key=lambda item: len(item[0]), reverse=True):
        rel = os.path.relpath(target_path, start=current_dir).replace(os.sep, "/")
        content = content.replace(source_filename, rel)

    asset_prefix = "" if current_dir == "." else "../"
    content = content.replace('href="img/', f'href="{asset_prefix}img/')
    content = content.replace('src="img/', f'src="{asset_prefix}img/')
    content = content.replace('href="doc/', f'href="{asset_prefix}doc/')
    content = content.replace('src="doc/', f'src="{asset_prefix}doc/')
    return content


def render_html(
    *,
    lang,
    title,
    description,
    content,
    canonical_url,
    home_url,
    styles_href,
    favicon_ico,
    favicon_png,
    logo_src,
    cs_url,
    en_url,
    de_url,
    nl_url,
    it_url,
    pl_url,
    x_default_url,
    cs_link,
    en_link,
    de_link,
    nl_link,
    it_link,
    pl_link,
    midi_url,
    keyboards_url,
    organ_url,
    services_url,
    cecilia_url,
    tabula_url,
    about_url,
    contact_url,
    json_ld,
    og_image,
    active_index,
    active_midi,
    active_keyboards,
    active_organ,
    active_services,
    active_cecilia,
    active_tabula,
    active_about,
    active_contact,
):
    cfg = LANG_CONFIG[lang]
    labels = PAGE_LABELS[lang]

    template = """<!DOCTYPE html>
<html lang="{html_lang}">

<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{title}</title>
  <link rel="icon" href="{favicon_ico}" sizes="any">
  <link rel="icon" type="image/png" href="{favicon_png}" sizes="512x512">
  <link rel="stylesheet" href="{styles_href}">
  <meta name="description" content="{description}">

  <link rel="canonical" href="{canonical_url}">
  <link rel="alternate" hreflang="cs" href="{cs_url}">
  <link rel="alternate" hreflang="en" href="{en_url}">
  <link rel="alternate" hreflang="de" href="{de_url}">
  <link rel="alternate" hreflang="nl" href="{nl_url}">
  <link rel="alternate" hreflang="it" href="{it_url}">
  <link rel="alternate" hreflang="pl" href="{pl_url}">
  <link rel="alternate" hreflang="x-default" href="{x_default_url}">

  <meta property="og:type" content="website">
  <meta property="og:title" content="{title}">
  <meta property="og:description" content="{description}">
  <meta property="og:url" content="{canonical_url}">
  <meta property="og:image" content="{og_image}">
  <meta property="og:locale" content="{og_locale}">
  <meta property="og:site_name" content="{site_name}">

  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="{title}">
  <meta name="twitter:description" content="{description}">
  <meta name="twitter:image" content="{og_image}">

  <script type="application/ld+json">
{json_ld}
  </script>
</head>

<body>
<div id="main-frame">
  <div id="header">
    <div id="lang-bar">
      <a href="{cs_link}" class="lang-switch" hreflang="cs">CS</a>
      <a href="{en_link}" class="lang-switch" hreflang="en">EN</a>
      <a href="{de_link}" class="lang-switch" hreflang="de">DE</a>
      <a href="{nl_link}" class="lang-switch" hreflang="nl">NL</a>
      <a href="{it_link}" class="lang-switch" hreflang="it">IT</a>
      <a href="{pl_link}" class="lang-switch" hreflang="pl">PL</a>
    </div>
    <div class="header-top">
      <div id="logo"><a href="{home_url}"><img src="{logo_src}" alt="{logo_alt}" width="100"></a></div>
      <div id="top-menu">
        <a href="{home_url}"{active_index}>{home_label}</a>
        <a href="{tabula_url}"{active_tabula}>{tabula_label}</a>
        <a href="{midi_url}"{active_midi}>{midi_label}</a>
        <a href="{keyboards_url}"{active_keyboards}>{keyboards_label}</a>
        <a href="{organ_url}"{active_organ}>{organ_label}</a>
        <a href="{services_url}"{active_services}>{services_label}</a>
        <a href="{cecilia_url}"{active_cecilia}>{cecilia_label}</a>
        <a href="{about_url}"{active_about}>{about_label}</a>
        <a href="{contact_url}"{active_contact}>{contact_label}</a>
      </div>
    </div>
  </div>

  <div id="content">
    <div class="text">

{content}

    </div>
  </div>

  <div id="footer">
    <div class="footer-inner">
      <span class="footer-copy">&copy; 2026 smartorgan.cz</span>
      <span class="footer-sep">&middot;</span>
      <span class="footer-author">Created by Jakub Mlnarik</span>
    </div>
  </div>
</div>

</body>
</html>
"""

    return template.format(
        html_lang=cfg["html_lang"],
        title=html.escape(title),
        description=html.escape(description),
        styles_href=styles_href,
        favicon_ico=favicon_ico,
        favicon_png=favicon_png,
        canonical_url=canonical_url,
        cs_url=cs_url,
        en_url=en_url,
        de_url=de_url,
        nl_url=nl_url,
        it_url=it_url,
        pl_url=pl_url,
        x_default_url=x_default_url,
        cs_link=cs_link,
        en_link=en_link,
        de_link=de_link,
        nl_link=nl_link,
        it_link=it_link,
        pl_link=pl_link,
        og_image=og_image,
        og_locale=cfg["og_locale"],
        site_name=html.escape(cfg["site_name"]),
        json_ld=json_ld,
        home_url=home_url,
        logo_src=logo_src,
        logo_alt=html.escape(cfg["logo_alt"]),
        home_label=html.escape(labels["index"]),
        midi_url=midi_url,
        midi_label=html.escape(labels["midi"]),
        keyboards_url=keyboards_url,
        keyboards_label=html.escape(labels["keyboards"]),
        organ_url=organ_url,
        organ_label=html.escape(labels["organ"]),
        services_url=services_url,
        services_label=html.escape(labels["services"]),
        cecilia_url=cecilia_url,
        cecilia_label=html.escape(labels["cecilia"]),
        tabula_url=tabula_url,
        tabula_label=html.escape(labels["tabula-magna"]),
        about_url=about_url,
        about_label=html.escape(labels["about"]),
        contact_url=contact_url,
        contact_label=html.escape(labels["contact"]),
        active_index=active_index,
        active_midi=active_midi,
        active_keyboards=active_keyboards,
        active_organ=active_organ,
        active_services=active_services,
        active_cecilia=active_cecilia,
        active_tabula=active_tabula,
        active_about=active_about,
        active_contact=active_contact,
        content=content,
    )


def cleanup_generated_outputs(out_dir):
    """Remove previously generated site files before rebuilding."""
    for directory in ("cs", "en", "de", "nl", "it", "pl"):
        path = os.path.join(out_dir, directory)
        if os.path.isdir(path):
            shutil.rmtree(path)

    for entry in os.listdir(out_dir):
        path = os.path.join(out_dir, entry)
        if not os.path.isfile(path):
            continue
        if entry == "index.html" or entry == "sitemap.xml":
            os.remove(path)
            continue
        if entry.endswith((".html", ".htm")):
            os.remove(path)


# ── Sitemap ────────────────────────────────────────────────────────────────

SITEMAP_PRIORITIES = {
    "index": "1.0",
    "organ": "0.9",
    "keyboards": "0.8",
    "midi": "0.8",
    "cecilia": "0.3",
    "tabula-magna": "0.9",
    "services": "0.6",
    "about": "0.5",
    "contact": "0.5",
}

SITEMAP_FREQUENCIES = {
    "index": "monthly",
    "organ": "monthly",
    "keyboards": "monthly",
    "midi": "monthly",
    "cecilia": "yearly",
    "tabula-magna": "monthly",
    "services": "yearly",
    "about": "yearly",
    "contact": "yearly",
}


def generate_sitemap(pages, base_url, out_dir):
    """Generate sitemap.xml with hreflang annotations for CS/EN/DE/NL pages."""
    by_id: dict[str, list] = {}
    for entry in pages:
        filename, lang, _title, _h1, active, _keywords, _description = entry
        by_id.setdefault(active, []).append((filename, lang))

    lines = []
    lines.append('<?xml version="1.0" encoding="UTF-8"?>\n')
    lines.append('<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"\n')
    lines.append('        xmlns:xhtml="http://www.w3.org/1999/xhtml">\n')

    for page_id, versions in by_id.items():
        for filename, lang in versions:
            content_file = os.path.join("content", filename)

            lastmod = ""
            if os.path.exists(content_file):
                mtime = os.path.getmtime(content_file)
                lastmod = datetime.fromtimestamp(mtime, tz=timezone.utc).strftime("%Y-%m-%d")

            priority = SITEMAP_PRIORITIES.get(page_id, "0.5")
            changefreq = SITEMAP_FREQUENCIES.get(page_id, "monthly")

            url = page_public_url(base_url, lang, filename, page_id)
            cs_version = next(item for item in versions if item[1] == "cs")
            cs_url = page_public_url(base_url, "cs", cs_version[0], page_id)
            en_version = next(item for item in versions if item[1] == "en")
            en_url = page_public_url(base_url, "en", en_version[0], page_id)
            de_version = next(item for item in versions if item[1] == "de")
            de_url = page_public_url(base_url, "de", de_version[0], page_id)
            nl_version = next(item for item in versions if item[1] == "nl")
            nl_url = page_public_url(base_url, "nl", nl_version[0], page_id)
            it_version = next(item for item in versions if item[1] == "it")
            it_url = page_public_url(base_url, "it", it_version[0], page_id)
            pl_version = next(item for item in versions if item[1] == "pl")
            pl_url = page_public_url(base_url, "pl", pl_version[0], page_id)

            lines.append("  <url>\n")
            lines.append(f"    <loc>{url}</loc>\n")
            if lastmod:
                lines.append(f"    <lastmod>{lastmod}</lastmod>\n")
            lines.append(f"    <changefreq>{changefreq}</changefreq>\n")
            lines.append(f"    <priority>{priority}</priority>\n")
            lines.append(f'    <xhtml:link rel="alternate" hreflang="cs" href="{cs_url}" />\n')
            lines.append(f'    <xhtml:link rel="alternate" hreflang="en" href="{en_url}" />\n')
            lines.append(f'    <xhtml:link rel="alternate" hreflang="de" href="{de_url}" />\n')
            lines.append(f'    <xhtml:link rel="alternate" hreflang="nl" href="{nl_url}" />\n')
            lines.append(f'    <xhtml:link rel="alternate" hreflang="it" href="{it_url}" />\n')
            lines.append(f'    <xhtml:link rel="alternate" hreflang="pl" href="{pl_url}" />\n')
            lines.append(f'    <xhtml:link rel="alternate" hreflang="x-default" href="{cs_url}" />\n')
            lines.append("  </url>\n")

    lines.append('</urlset>\n')

    out_path = os.path.join(out_dir, "sitemap.xml")
    with open(out_path, "w", encoding="utf-8") as f:
        f.writelines(lines)
    print(f"✓  Generated {out_path}")


# ── Redirect stubs for old URL structure ──────────────────────────────────
# GitHub Pages does not support server-side redirects, so we generate small
# HTML stub files at the old URLs that redirect via <meta refresh> (0-second
# delay). Google treats 0-second meta refresh as equivalent to a 301 redirect.

OLD_URL_MAP = {
    # (old_filename, lang, page_id) -> new URL path
    # Czech
    ("index-cz.html", "cs", "index"): "/",
    ("keyboards-cz.htm", "cs", "keyboards"): "/cs/keyboards.html",
    ("midi-modules-cz.htm", "cs", "midi"): "/cs/midi-modules.html",
    ("organ-cz.htm", "cs", "organ"): "/cs/organ.html",
    ("services-cz.htm", "cs", "services"): "/cs/services.html",
    ("cecilia-cz.htm", "cs", "cecilia"): "/cs/cecilia.html",
    ("about-cz.htm", "cs", "about"): "/cs/about.html",
    ("contact-cz.htm", "cs", "contact"): "/cs/contact.html",
    # English — note: index.html at root is now the Czech homepage copy,
    # so no redirect stub is generated for it (it would overwrite the homepage).
    # The old English index at /index.html is gone; visitors get the Czech homepage.
    ("keyboards.htm", "en", "keyboards"): "/en/keyboards.html",
    ("midi-modules.htm", "en", "midi"): "/en/midi-modules.html",
    ("organ.htm", "en", "organ"): "/en/organ.html",
    ("services.htm", "en", "services"): "/en/services.html",
    ("cecilia.htm", "en", "cecilia"): "/en/cecilia.html",
    ("about.htm", "en", "about"): "/en/about.html",
    ("contact.htm", "en", "contact"): "/en/contact.html",
    # German
    ("index-de.html", "de", "index"): "/de/",
    ("keyboards-de.htm", "de", "keyboards"): "/de/keyboards.html",
    ("midi-modules-de.htm", "de", "midi"): "/de/midi-modules.html",
    ("organ-de.htm", "de", "organ"): "/de/organ.html",
    ("services-de.htm", "de", "services"): "/de/services.html",
    ("cecilia-de.htm", "de", "cecilia"): "/de/cecilia.html",
    ("about-de.htm", "de", "about"): "/de/about.html",
    ("contact-de.htm", "de", "contact"): "/de/contact.html",
    # Dutch
    ("index-nl.html", "nl", "index"): "/nl/",
    ("keyboards-nl.htm", "nl", "keyboards"): "/nl/keyboards.html",
    ("midi-modules-nl.htm", "nl", "midi"): "/nl/midi-modules.html",
    ("organ-nl.htm", "nl", "organ"): "/nl/organ.html",
    ("services-nl.htm", "nl", "services"): "/nl/services.html",
    ("cecilia-nl.htm", "nl", "cecilia"): "/nl/cecilia.html",
    ("about-nl.htm", "nl", "about"): "/nl/about.html",
    ("contact-nl.htm", "nl", "contact"): "/nl/contact.html",
}


def redirect_stub_html(new_url):
    """Return the HTML for a 0-second meta-refresh redirect stub."""
    return f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="UTF-8">
  <meta http-equiv="refresh" content="0; url={new_url}">
  <link rel="canonical" href="{new_url}">
  <script>location.replace("{new_url}")</script>
  <title>Redirecting&hellip;</title>
</head>
<body>
  <a href="{new_url}">Redirecting to {new_url}</a>
</body>
</html>
"""


def write_redirect_stub(out_path, new_url):
    """Write a redirect stub file at out_path pointing to new_url."""
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(redirect_stub_html(new_url))


def generate_redirect_stubs(base_url, out_dir):
    """Generate small HTML stub files at old URLs that redirect to new URLs.
    
    GitHub Pages does not support server-side 301 redirects, so we create
    stub files with a 0-second meta refresh. Google treats this as a
    permanent redirect and transfers ranking signals to the new URL.
    """
    for (old_filename, _lang, _page_id), new_path in OLD_URL_MAP.items():
        new_url = f"{base_url}{new_path}"
        out_path = os.path.join(out_dir, old_filename)
        write_redirect_stub(out_path, new_url)
        print(f"✓  Redirect stub: {old_filename} → {new_url}")


# ── Build ──────────────────────────────────────────────────────────────────

def build():
    # Ensure output directory (current dir)
    out_dir = "."
    cleanup_generated_outputs(out_dir)
    img_dir = os.path.join(out_dir, "img")
    generate_favicon_assets(img_dir, out_dir)

    # Determine base URL from CNAME
    cname_file = os.path.join(out_dir, "CNAME")
    if os.path.exists(cname_file):
        with open(cname_file) as f:
            domain = f.read().strip()
    else:
        domain = "smartorgan.cz"
    base_url = f"https://{domain}"

    source_output_paths = {}
    filename_by_active_lang = {}
    for filename, lang, title, h1, active, keywords, description in PAGES:
        source_output_paths[filename] = page_output_path(out_dir, lang, filename, active)
        filename_by_active_lang.setdefault(active, {})[lang] = filename

    page_ids = ["index", "keyboards", "midi", "organ", "services", "cecilia", "tabula-magna", "about", "contact"]

    for filename, lang, title, h1, active, keywords, description in PAGES:
        # Read content snippet
        content_file = os.path.join("content", filename)
        if not os.path.exists(content_file):
            print(f"⚠  Missing content file: {content_file}")
            continue

        with open(content_file, "r", encoding="utf-8") as f:
            content = f.read().rstrip()

        current_out_path = page_output_path(out_dir, lang, filename, active)
        styles_href = relative_url(current_out_path, os.path.join(out_dir, "styles.css"))
        favicon_ico = relative_url(current_out_path, os.path.join(out_dir, "favicon.ico"))
        favicon_png = relative_url(current_out_path, os.path.join(out_dir, "favicon.png"))
        logo_src = relative_url(current_out_path, os.path.join(out_dir, "img", "logo-transparent.png"))
        og_image = f"{base_url}/img/logo-transparent.png"

        content = process_content_images(content, img_dir)
        content = rewrite_content_links(content, current_out_path, source_output_paths)

        home_filename = filename_by_active_lang["index"][lang]
        home_url = page_public_path(lang, home_filename, "index")
        home_url_abs = page_public_url(base_url, lang, home_filename, "index")
        canonical_url = page_public_url(base_url, lang, filename, active)

        alternate_urls = {
            "cs": page_public_url(base_url, "cs", filename_by_active_lang[active]["cs"], active),
            "en": page_public_url(base_url, "en", filename_by_active_lang[active]["en"], active),
            "de": page_public_url(base_url, "de", filename_by_active_lang[active]["de"], active),
            "nl": page_public_url(base_url, "nl", filename_by_active_lang[active]["nl"], active),
            "it": page_public_url(base_url, "it", filename_by_active_lang[active]["it"], active),
            "pl": page_public_url(base_url, "pl", filename_by_active_lang[active]["pl"], active),
        }
        alternate_urls["x-default"] = alternate_urls["cs"]

        lang_switch_links = {
            target_lang: page_public_path(
                target_lang,
                filename_by_active_lang[active][target_lang],
                active,
            )
            for target_lang in LANGS
        }

        nav_urls = {
            page_id: relative_url(current_out_path, page_output_path(out_dir, lang, filename_by_active_lang[page_id][lang], page_id))
            for page_id in page_ids
        }

        json_ld_raw = generate_json_ld(active, lang, title, description, canonical_url, base_url, home_url_abs)
        json_ld_indented = "\n".join("  " + line for line in json_ld_raw.split("\n"))

        html_out = render_html(
            lang=lang,
            title=title,
            description=description,
            content=content,
            canonical_url=canonical_url,
            home_url=home_url,
            styles_href=styles_href,
            favicon_ico=favicon_ico,
            favicon_png=favicon_png,
            logo_src=logo_src,
            cs_url=alternate_urls["cs"],
            en_url=alternate_urls["en"],
            de_url=alternate_urls["de"],
            nl_url=alternate_urls["nl"],
            it_url=alternate_urls["it"],
            pl_url=alternate_urls["pl"],
            x_default_url=alternate_urls["x-default"],
            cs_link=lang_switch_links["cs"],
            en_link=lang_switch_links["en"],
            de_link=lang_switch_links["de"],
            nl_link=lang_switch_links["nl"],
            it_link=lang_switch_links["it"],
            pl_link=lang_switch_links["pl"],
            midi_url=nav_urls["midi"],
            keyboards_url=nav_urls["keyboards"],
            organ_url=nav_urls["organ"],
            services_url=nav_urls["services"],
            cecilia_url=nav_urls["cecilia"],
            tabula_url=nav_urls["tabula-magna"],
            about_url=nav_urls["about"],
            contact_url=nav_urls["contact"],
            json_ld=json_ld_indented,
            og_image=og_image,
            active_index=active_class("index", active),
            active_midi=active_class("midi", active),
            active_keyboards=active_class("keyboards", active),
            active_organ=active_class("organ", active),
            active_services=active_class("services", active),
            active_cecilia=active_class("cecilia", active),
            active_tabula=active_class("tabula-magna", active),
            active_about=active_class("about", active),
            active_contact=active_class("contact", active),
        )

        out_path = page_output_path(out_dir, lang, filename, active)
        out_dirname = os.path.dirname(out_path)
        if out_dirname:
            os.makedirs(out_dirname, exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(html_out)
            f.write("\n")

        print(f"✓  Generated {out_path}")

    # Also generate root index.html as a copy of cs/index.html for .cz domain SEO.
    # We read the cs/ version and re-root relative paths to root level.
    root_index_src = os.path.join(out_dir, "cs", "index.html")
    root_index_out = os.path.join(out_dir, "index.html")
    if os.path.exists(root_index_src):
        with open(root_index_src, "r", encoding="utf-8") as f:
            root_html = f.read()
        # Re-root asset paths from cs/ level to root level
        root_html = root_html.replace('href="../favicon.', 'href="favicon.')
        root_html = root_html.replace('href="../styles.css"', 'href="styles.css"')
        root_html = root_html.replace('href="../img/', 'href="img/')
        root_html = root_html.replace('src="../img/', 'src="img/')
        root_html = root_html.replace('href="../doc/', 'href="doc/')
        root_html = root_html.replace('src="../doc/', 'src="doc/')
        # Fix page links: in cs/ folder they point to same-folder, but at root they
        # need the cs/ prefix for non-index pages. (Homepage and language-switch
        # links are root-absolute, so they need no rewriting.)
        for page_id in ["keyboards", "midi-modules", "organ", "services", "cecilia", "tabula-magna", "about", "contact"]:
            slug = page_id
            root_html = root_html.replace(f'href="{slug}.html"', f'href="cs/{slug}.html"')
        with open(root_index_out, "w", encoding="utf-8") as f:
            f.write(root_html)
            f.write("\n")
        print(f"✓  Generated {root_index_out}")

        # /cs/index.html duplicates the root homepage; turn it into a redirect
        # to '/' so there is exactly one canonical Czech homepage URL.
        write_redirect_stub(root_index_src, f"{base_url}/")
        print(f"✓  Redirect stub: cs/index.html → {base_url}/")

    generate_sitemap(PAGES, base_url, out_dir)
    generate_redirect_stubs(base_url, out_dir)


if __name__ == "__main__":
    build()