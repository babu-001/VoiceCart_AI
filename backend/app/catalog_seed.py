"""150 unique, realistic electronics products across 7 categories for VoiceCart AI."""
from __future__ import annotations

from urllib.parse import quote


def svg_product_image(name: str, category: str, brand: str, color: str) -> str:
    safe_name = name.replace("&", "and")[:30]
    safe_cat = category.replace("&", "and")
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="320" height="200" viewBox="0 0 320 200">'
        f'<rect width="320" height="200" rx="14" fill="{color}"/>'
        f'<text x="18" y="42" fill="#cbd5e1" font-family="Arial,sans-serif" font-size="12" font-weight="bold">{safe_cat.upper()}</text>'
        f'<text x="18" y="72" fill="#38bdf8" font-family="Arial,sans-serif" font-size="14" font-weight="bold">{brand}</text>'
        f'<text x="18" y="112" fill="#ffffff" font-family="Arial,sans-serif" font-size="16" font-weight="bold">{safe_name}</text>'
        f'<text x="18" y="165" fill="#94a3b8" font-family="Arial,sans-serif" font-size="12">VoiceCart Electronics</text>'
        f"</svg>"
    )
    return f"data:image/svg+xml;utf8,{quote(svg)}"


_PALETTES = {
    "Smartphones": "#1e3a8a",
    "Laptops": "#312e81",
    "Headphones & Earbuds": "#334155",
    "Smartwatches": "#065f46",
    "Tablets": "#1e293b",
    "Accessories": "#0369a1",
    "Cameras & Gaming": "#581c87",
    "Smart TVs": "#0f766e",
}


def _make(
    pid: str,
    name: str,
    category: str,
    brand: str,
    price: float,
    stock: int,
    rating: float,
    reviews: int,
    desc: str,
    specs: dict[str, str],
    featured: bool = False,
    bestseller: bool = False,
) -> dict:
    return {
        "id": pid,
        "name": name,
        "category": category,
        "brand": brand,
        "description": desc,
        "price": float(price),
        "stock": int(stock),
        "rating": float(rating),
        "review_count": int(reviews),
        "is_featured": 1 if featured else 0,
        "is_bestseller": 1 if bestseller else 0,
        "specs": specs,
        "image_url": svg_product_image(name, category, brand, _PALETTES[category]),
    }


def build_catalog() -> list[dict]:
    items: list[dict] = []

    # 1. Smartphones (30)
    smartphones = [
        ("SM-01", "Samsung Galaxy M17 5G (128GB)", "Samsung", 17999, 15, 4.4, 3420, "6.6-inch Super AMOLED, 6000mAh battery, 50MP triple camera.", {"RAM": "6 GB", "Storage": "128 GB", "Battery": "6000 mAh"}, True, True),
        ("SM-02", "Samsung Galaxy F07 (64GB)", "Samsung", 11999, 22, 4.2, 1890, "6.7-inch PLS LCD, 5000mAh battery, 50MP dual camera.", {"RAM": "4 GB", "Storage": "64 GB", "Battery": "5000 mAh"}, False, True),
        ("SM-03", "Samsung Galaxy A35 5G (128GB)", "Samsung", 27999, 10, 4.5, 2150, "IP67 water resistant, Super AMOLED 120Hz, Nightography camera.", {"RAM": "8 GB", "Storage": "128 GB", "Battery": "5000 mAh"}, True, False),
        ("SM-04", "Samsung Galaxy S24 FE 5G (256GB)", "Samsung", 49999, 7, 4.6, 1240, "Galaxy AI features, Dynamic AMOLED 2X, 50MP pro-grade camera.", {"RAM": "8 GB", "Storage": "256 GB", "Battery": "4700 mAh"}, True, False),
        ("SM-05", "Apple iPhone 15 (128GB)", "Apple", 64999, 9, 4.8, 8920, "A16 Bionic chip, Dynamic Island, 48MP Main camera, USB-C.", {"Storage": "128 GB", "Display": "6.1-inch Super Retina XDR", "Chip": "A16 Bionic"}, True, True),
        ("SM-06", "Apple iPhone 14 (128GB)", "Apple", 54999, 11, 4.7, 11200, "A15 Bionic chip, Ceramic Shield, all-day battery life.", {"Storage": "128 GB", "Display": "6.1-inch OLED", "Chip": "A15 Bionic"}, False, True),
        ("SM-07", "Apple iPhone 16 (256GB)", "Apple", 84900, 6, 4.9, 1540, "A18 chip, Camera Control, 48MP Fusion camera.", {"Storage": "256 GB", "Display": "6.1-inch Super Retina XDR", "Chip": "A18"}, True, False),
        ("SM-08", "OnePlus Nord CE 4 Lite 5G", "OnePlus", 18999, 19, 4.3, 4120, "5500mAh battery, 80W SUPERVOOC charging, 120Hz AMOLED.", {"RAM": "8 GB", "Storage": "128 GB", "Charging": "80W"}, False, True),
        ("SM-09", "OnePlus Nord 4 5G (256GB)", "OnePlus", 29999, 12, 4.5, 2980, "Metal unibody design, Snapdragon 7+ Gen 3, 100W fast charge.", {"RAM": "8 GB", "Storage": "256 GB", "Battery": "5500 mAh"}, True, False),
        ("SM-10", "OnePlus 12R 5G (128GB)", "OnePlus", 39999, 8, 4.6, 3650, "Snapdragon 8 Gen 2, 120Hz ProXDR display, 5500mAh battery.", {"RAM": "8 GB", "Storage": "128 GB", "Battery": "5500 mAh"}, False, False),
        ("SM-11", "Redmi Note 14 Pro 5G", "Redmi", 19499, 16, 4.4, 3100, "120Hz AMOLED, 5500mAh battery, 67W turbo charge.", {"RAM": "8 GB", "Storage": "128 GB", "Battery": "5500 mAh"}, False, True),
        ("SM-12", "Redmi 13C 5G (128GB)", "Redmi", 10999, 25, 4.1, 5240, "MediaTek Dimensity 6100+, 90Hz display, 50MP AI camera.", {"RAM": "6 GB", "Storage": "128 GB", "Battery": "5000 mAh"}, False, False),
        ("SM-13", "Redmi A3X (64GB)", "Redmi", 7499, 30, 4.0, 2100, "6.71-inch 90Hz display, 5000mAh battery, stylish glass back.", {"RAM": "4 GB", "Storage": "64 GB", "Battery": "5000 mAh"}, False, False),
        ("SM-14", "Redmi Note 13 5G (256GB)", "Redmi", 17999, 14, 4.3, 4410, "108MP triple camera, ultra-slim bezels, 33W fast charger.", {"RAM": "8 GB", "Storage": "256 GB", "Battery": "5000 mAh"}, False, False),
        ("SM-15", "Realme Narzo 70x 5G", "Realme", 12999, 20, 4.3, 2890, "45W SUPERVOOC, 120Hz display, Dimensity 6100+ 5G.", {"RAM": "6 GB", "Storage": "128 GB", "Battery": "5000 mAh"}, False, True),
        ("SM-16", "Realme 13 Pro 5G (256GB)", "Realme", 25999, 10, 4.4, 1520, "Sony LYT-600 OIS camera, 120Hz curved AMOLED.", {"RAM": "8 GB", "Storage": "256 GB", "Battery": "5200 mAh"}, False, False),
        ("SM-17", "Realme GT 6T 5G (128GB)", "Realme", 30999, 8, 4.5, 1940, "Snapdragon 7+ Gen 3, 120W fast charging, 6000 nits display.", {"RAM": "8 GB", "Storage": "128 GB", "Battery": "5500 mAh"}, False, False),
        ("SM-18", "Vivo T3 5G (128GB)", "Vivo", 18499, 15, 4.4, 2760, "Dimensity 7200, Sony IMX882 OIS camera, 120Hz AMOLED.", {"RAM": "8 GB", "Storage": "128 GB", "Battery": "5000 mAh"}, False, False),
        ("SM-19", "Vivo V40 5G (256GB)", "Vivo", 34999, 9, 4.5, 1180, "ZEISS multifocal portrait camera, 5500mAh ultra-slim battery.", {"RAM": "8 GB", "Storage": "256 GB", "Battery": "5500 mAh"}, False, False),
        ("SM-20", "Vivo Y28s 5G (128GB)", "Vivo", 13999, 18, 4.2, 980, "5000mAh battery, 90Hz sunlight display, 50MP camera.", {"RAM": "6 GB", "Storage": "128 GB", "Battery": "5000 mAh"}, False, False),
        ("SM-21", "Oppo F27 Pro+ 5G (128GB)", "Oppo", 27999, 11, 4.4, 1650, "IP69 waterproof rating, 3D curved AMOLED, 67W SUPERVOOC.", {"RAM": "8 GB", "Storage": "128 GB", "Battery": "5000 mAh"}, False, False),
        ("SM-22", "Oppo A3 Pro 5G (128GB)", "Oppo", 16999, 17, 4.2, 1340, "Damage-proof armor body, 5100mAh battery, 45W charge.", {"RAM": "8 GB", "Storage": "128 GB", "Battery": "5100 mAh"}, False, False),
        ("SM-23", "Oppo Reno 12 5G (256GB)", "Oppo", 32999, 8, 4.5, 1120, "AI Eraser 2.0, 120Hz curved AMOLED, 80W fast charging.", {"RAM": "8 GB", "Storage": "256 GB", "Battery": "5000 mAh"}, False, False),
        ("SM-24", "Motorola G64 5G (128GB)", "Motorola", 14999, 21, 4.3, 3890, "6000mAh battery, 50MP OIS camera, stereo Dolby Atmos.", {"RAM": "8 GB", "Storage": "128 GB", "Battery": "6000 mAh"}, False, True),
        ("SM-25", "Motorola Edge 50 Fusion (128GB)", "Motorola", 22999, 13, 4.5, 2430, "144Hz pOLED curved display, IP68 protection, Sony LYT-700C.", {"RAM": "8 GB", "Storage": "128 GB", "Battery": "5000 mAh"}, True, False),
        ("SM-26", "Motorola G45 5G (128GB)", "Motorola", 11999, 24, 4.2, 2670, "Snapdragon 6s Gen 3, vegan leather finish, 120Hz display.", {"RAM": "8 GB", "Storage": "128 GB", "Battery": "5000 mAh"}, False, False),
        ("SM-27", "Google Pixel 8a (128GB)", "Google", 44999, 7, 4.6, 1780, "Google Tensor G3, Best Take & Audio Magic Eraser, 7 years updates.", {"RAM": "8 GB", "Storage": "128 GB", "Chip": "Tensor G3"}, True, False),
        ("SM-28", "Google Pixel 8 (128GB)", "Google", 58999, 5, 4.7, 2190, "Actua 120Hz display, Tensor G3, flagship Pixel camera.", {"RAM": "8 GB", "Storage": "128 GB", "Chip": "Tensor G3"}, False, False),
        ("SM-29", "Google Pixel 7a (128GB)", "Google", 34999, 9, 4.5, 3140, "64MP dual camera, Tensor G2, wireless charging support.", {"RAM": "8 GB", "Storage": "128 GB", "Chip": "Tensor G2"}, False, False),
        ("SM-30", "Samsung Galaxy M35 5G (128GB)", "Samsung", 16499, 16, 4.4, 2910, "6000mAh battery, Corning Gorilla Glass Victus+, 120Hz sAMOLED.", {"RAM": "6 GB", "Storage": "128 GB", "Battery": "6000 mAh"}, False, False),
    ]
    for row in smartphones:
        items.append(_make(row[0], row[1], "Smartphones", row[2], row[3], row[4], row[5], row[6], row[7], row[8], row[9], row[10]))

    # 2. Laptops (25)
    laptops = [
        ("LP-01", "HP Pavilion 15 Ryzen 5", "HP", 49500, 8, 4.4, 1540, "15.6-inch FHD IPS, 16GB RAM, 512GB NVMe SSD, backlit keyboard.", {"CPU": "Ryzen 5", "RAM": "16 GB", "Storage": "512 GB SSD"}, True, True),
        ("LP-02", "HP 15s Intel Core i3 12th Gen", "HP", 36990, 14, 4.2, 2310, "Lightweight everyday laptop, 8GB RAM, 512GB SSD, anti-glare.", {"CPU": "Core i3 12th Gen", "RAM": "8 GB", "Storage": "512 GB SSD"}, False, True),
        ("LP-03", "HP Victus Gaming Ryzen 5", "HP", 58990, 6, 4.5, 1120, "RTX 2050 4GB GPU, 144Hz FHD display, 16GB RAM, 512GB SSD.", {"CPU": "Ryzen 5", "GPU": "RTX 2050", "RAM": "16 GB"}, False, False),
        ("LP-04", "HP Envy x360 2-in-1 Core i5", "HP", 79990, 4, 4.6, 540, "Touchscreen convertible laptop, 16GB RAM, 512GB SSD, stylus support.", {"CPU": "Core i5", "RAM": "16 GB", "Type": "2-in-1 Touch"}, True, False),
        ("LP-05", "Dell Inspiron 15 Core i5 13th Gen", "Dell", 54990, 10, 4.4, 1430, "15.6-inch FHD 120Hz, 16GB RAM, 512GB SSD, Windows 11.", {"CPU": "Core i5 13th Gen", "RAM": "16 GB", "Storage": "512 GB SSD"}, False, True),
        ("LP-06", "Dell Vostro 15 Core i3", "Dell", 35490, 12, 4.1, 980, "Business-ready 15.6-inch laptop, 8GB RAM, 512GB SSD.", {"CPU": "Core i3", "RAM": "8 GB", "Storage": "512 GB SSD"}, False, False),
        ("LP-07", "Dell G15 Gaming Core i5", "Dell", 69990, 5, 4.5, 870, "RTX 3050 6GB GPU, 120Hz display, 16GB DDR5 RAM, 512GB SSD.", {"CPU": "Core i5", "GPU": "RTX 3050", "RAM": "16 GB"}, False, False),
        ("LP-08", "Dell XPS 13 OLED Core Ultra 7", "Dell", 134990, 3, 4.8, 320, "13.4-inch 3K OLED touch display, 16GB LPDDR5x, 1TB SSD.", {"CPU": "Core Ultra 7", "RAM": "16 GB", "Storage": "1 TB SSD"}, True, False),
        ("LP-09", "Lenovo IdeaPad Slim 3 Core i5", "Lenovo", 46990, 11, 4.4, 2840, "15.6-inch FHD, Intel Core i5 12th Gen, 16GB RAM, 512GB SSD.", {"CPU": "Core i5 12th Gen", "RAM": "16 GB", "Storage": "512 GB SSD"}, True, True),
        ("LP-10", "Lenovo IdeaPad Slim 1 Ryzen 3", "Lenovo", 29990, 16, 4.1, 1950, "Budget student laptop, 8GB RAM, 512GB SSD, Dolby Audio.", {"CPU": "Ryzen 3", "RAM": "8 GB", "Storage": "512 GB SSD"}, False, False),
        ("LP-11", "Lenovo LOQ Gaming Core i5", "Lenovo", 64990, 7, 4.6, 1310, "RTX 3050 GPU, 144Hz IPS display, 16GB RAM, 512GB SSD.", {"CPU": "Core i5", "GPU": "RTX 3050", "RAM": "16 GB"}, False, False),
        ("LP-12", "Lenovo ThinkPad E14 Gen 5", "Lenovo", 62990, 6, 4.6, 610, "14-inch WUXGA anti-glare, military-grade durability, 16GB RAM.", {"CPU": "Core i5", "RAM": "16 GB", "Storage": "512 GB SSD"}, False, False),
        ("LP-13", "Asus Vivobook 15 Core i5", "Asus", 45990, 13, 4.3, 1720, "180-degree lay-flat hinge, 16GB RAM, 512GB SSD, fingerprint sensor.", {"CPU": "Core i5", "RAM": "16 GB", "Storage": "512 GB SSD"}, False, True),
        ("LP-14", "Asus Vivobook Go 14 Ryzen 5", "Asus", 38990, 15, 4.2, 1190, "Ultra-light 14-inch laptop, 8GB RAM, 512GB SSD.", {"CPU": "Ryzen 5", "RAM": "8 GB", "Storage": "512 GB SSD"}, False, False),
        ("LP-15", "Asus TUF Gaming A15 Ryzen 7", "Asus", 74990, 6, 4.7, 2150, "RTX 4050 GPU, 144Hz adaptive sync, 16GB RAM, 90Wh battery.", {"CPU": "Ryzen 7", "GPU": "RTX 4050", "RAM": "16 GB"}, True, False),
        ("LP-16", "Asus Zenbook 14 OLED Core Ultra 5", "Asus", 89990, 4, 4.7, 480, "14-inch 2.8K OLED, 16GB RAM, 1TB SSD, 1.2kg slim metal chassis.", {"CPU": "Core Ultra 5", "RAM": "16 GB", "Storage": "1 TB SSD"}, False, False),
        ("LP-17", "Acer Aspire Lite Core i5", "Acer", 41990, 14, 4.2, 1490, "15.6-inch FHD metal body, 16GB RAM, 512GB SSD.", {"CPU": "Core i5", "RAM": "16 GB", "Storage": "512 GB SSD"}, False, False),
        ("LP-18", "Acer Nitro V Gaming Core i5", "Acer", 67990, 7, 4.5, 1620, "RTX 4050 6GB GPU, 144Hz FHD display, 16GB DDR5 RAM.", {"CPU": "Core i5", "GPU": "RTX 4050", "RAM": "16 GB"}, False, False),
        ("LP-19", "Acer Swift Go 14 OLED", "Acer", 69990, 5, 4.5, 390, "14-inch 2.8K OLED 90Hz, 16GB RAM, 512GB SSD.", {"CPU": "Core i5", "RAM": "16 GB", "Display": "14-inch OLED"}, False, False),
        ("LP-20", "Apple MacBook Air M2 (13-inch)", "Apple", 89900, 8, 4.9, 4320, "Apple M2 chip, 13.6-inch Liquid Retina, 18-hour battery, MagSafe.", {"Chip": "Apple M2", "RAM": "8 GB", "Storage": "256 GB SSD"}, True, True),
        ("LP-21", "Apple MacBook Air M3 (13-inch)", "Apple", 104900, 6, 4.9, 1890, "Apple M3 chip, 16GB unified memory, Wi-Fi 6E, silent fanless design.", {"Chip": "Apple M3", "RAM": "16 GB", "Storage": "256 GB SSD"}, True, False),
        ("LP-22", "Apple MacBook Pro 14 M3", "Apple", 159900, 4, 4.9, 640, "Liquid Retina XDR 120Hz display, 16GB RAM, 512GB SSD.", {"Chip": "Apple M3", "RAM": "16 GB", "Storage": "512 GB SSD"}, False, False),
        ("LP-23", "MSI Modern 14 Core i5", "MSI", 43990, 10, 4.3, 810, "1.4kg ultra-portable laptop, 16GB RAM, 512GB NVMe SSD.", {"CPU": "Core i5", "RAM": "16 GB", "Storage": "512 GB SSD"}, False, False),
        ("LP-24", "MSI Thin 15 Gaming Core i5", "MSI", 55990, 9, 4.3, 1050, "RTX 2050 GPU, 144Hz FHD display, 16GB RAM, 512GB SSD.", {"CPU": "Core i5", "GPU": "RTX 2050", "RAM": "16 GB"}, False, False),
        ("LP-25", "MSI Katana 15 Core i7", "MSI", 94990, 4, 4.6, 470, "RTX 4060 8GB GPU, 144Hz IPS display, 16GB DDR5, 1TB SSD.", {"CPU": "Core i7", "GPU": "RTX 4060", "RAM": "16 GB"}, False, False),
    ]
    for row in laptops:
        items.append(_make(row[0], row[1], "Laptops", row[2], row[3], row[4], row[5], row[6], row[7], row[8], row[9], row[10]))

    # 3. Headphones & Earbuds (20)
    audio = [
        ("AU-01", "Sony WH-1000XM5 Wireless Headphones", "Sony", 24990, 12, 4.8, 3890, "Industry-leading ANC, 30-hour battery, crystal-clear calls.", {"Battery": "30 hours", "ANC": "Yes", "Type": "Over-Ear"}, True, True),
        ("AU-02", "Sony WH-CH720N Wireless ANC", "Sony", 8990, 18, 4.4, 2410, "Lightweight ANC headphones, 35-hour battery, multipoint pairing.", {"Battery": "35 hours", "ANC": "Yes", "Type": "Over-Ear"}, False, True),
        ("AU-03", "Sony WF-C700N True Wireless Earbuds", "Sony", 6990, 20, 4.3, 1520, "Compact ANC earbuds, IPX4 water resistant, 15-hour total playback.", {"Battery": "15 hours", "ANC": "Yes", "Type": "Earbuds"}, False, False),
        ("AU-04", "JBL Tune 770NC Wireless Headphones", "JBL", 5999, 22, 4.4, 3120, "Adaptive noise cancelling, 70-hour battery, JBL Pure Bass.", {"Battery": "70 hours", "ANC": "Yes", "Type": "Over-Ear"}, False, True),
        ("AU-05", "JBL Wave Beam TWS Earbuds", "JBL", 2799, 28, 4.2, 4210, "32-hour battery, deep bass, IP54 dust and splash resistant.", {"Battery": "32 hours", "Type": "Earbuds"}, False, False),
        ("AU-06", "JBL Live Pro 2 TWS Earbuds", "JBL", 9999, 11, 4.5, 980, "True Adaptive ANC, 40-hour playback, wireless charging.", {"Battery": "40 hours", "ANC": "Yes", "Type": "Earbuds"}, False, False),
        ("AU-07", "boAt Rockerz 550 Over-Ear Headphones", "boAt", 1799, 35, 4.2, 12400, "50mm dynamic drivers, 20-hour playback, dual Bluetooth/AUX.", {"Battery": "20 hours", "Drivers": "50 mm"}, False, True),
        ("AU-08", "boAt Airdopes 141 ANC Earbuds", "boAt", 1399, 40, 4.1, 15200, "32dB ANC, 42-hour playback, ASAP fast charge.", {"Battery": "42 hours", "ANC": "32 dB"}, False, True),
        ("AU-09", "boAt Nirvana Ion ANC Earbuds", "boAt", 2199, 25, 4.3, 5400, "120-hour total playback, dual EQ modes, quad mic ENx.", {"Battery": "120 hours", "ANC": "32 dB"}, False, False),
        ("AU-10", "Samsung Galaxy Buds2 Pro", "Samsung", 11999, 14, 4.6, 3290, "24-bit Hi-Fi audio, intelligent ANC, 360 Audio, IPX7.", {"Battery": "18 hours", "ANC": "Yes", "Waterproof": "IPX7"}, True, False),
        ("AU-11", "Samsung Galaxy Buds FE", "Samsung", 4999, 20, 4.4, 2180, "Ergonomic wing-tip fit, rich bass, active noise cancellation.", {"Battery": "30 hours", "ANC": "Yes"}, False, False),
        ("AU-12", "Samsung Galaxy Buds3 Pro", "Samsung", 17999, 9, 4.7, 740, "Dual amplifier, adaptive EQ & ANC, blade lights.", {"Battery": "26 hours", "ANC": "Adaptive"}, False, False),
        ("AU-13", "Apple AirPods Pro (2nd Gen USB-C)", "Apple", 21900, 11, 4.9, 6780, "H2 chip, 2x ANC, Adaptive Audio, MagSafe USB-C case.", {"Chip": "Apple H2", "ANC": "Yes", "Charging": "USB-C / MagSafe"}, True, True),
        ("AU-14", "Apple AirPods (3rd Gen)", "Apple", 16900, 13, 4.7, 3420, "Spatial Audio with dynamic head tracking, sweat resistant.", {"Battery": "30 hours", "Spatial Audio": "Yes"}, False, False),
        ("AU-15", "Apple AirPods Max", "Apple", 54900, 4, 4.8, 920, "Over-ear studio acoustics, computational audio, knit mesh canopy.", {"Battery": "20 hours", "ANC": "Yes", "Type": "Over-Ear"}, False, False),
        ("AU-16", "Noise Buds VS104 Max TWS", "Noise", 1499, 30, 4.1, 4890, "45-hour playtime, ANC, Instacharge 10min=180min.", {"Battery": "45 hours", "ANC": "25 dB"}, False, False),
        ("AU-17", "Noise Two Wireless Headphones", "Noise", 1699, 26, 4.2, 3150, "50-hour playtime, low latency, dual pairing.", {"Battery": "50 hours", "Type": "On-Ear"}, False, False),
        ("AU-18", "Realme Buds Air 6 Pro", "Realme", 4499, 19, 4.5, 2240, "50dB smart ANC, LDAC Hi-Res audio, 40-hour battery.", {"Battery": "40 hours", "ANC": "50 dB"}, True, False),
        ("AU-19", "Realme Buds T310 TWS", "Realme", 2199, 24, 4.4, 3680, "46dB hybrid ANC, 12.4mm dynamic bass driver, 40-hour battery.", {"Battery": "40 hours", "ANC": "46 dB"}, False, False),
        ("AU-20", "Sony ULT Wear Wireless Headphones", "Sony", 15990, 10, 4.6, 860, "Massive ULT bass button, noise cancelling, 30-hour battery.", {"Battery": "30 hours", "ANC": "Yes", "Type": "Over-Ear"}, False, False),
    ]
    for row in audio:
        items.append(_make(row[0], row[1], "Headphones & Earbuds", row[2], row[3], row[4], row[5], row[6], row[7], row[8], row[9], row[10]))

    # 4. Smartwatches (15)
    watches = [
        ("SW-01", "Apple Watch Series 9 (41mm GPS)", "Apple", 36900, 8, 4.8, 2890, "S9 SiP chip, double tap gesture, Always-On Retina display.", {"Display": "Always-On OLED", "Waterproof": "50m"}, True, True),
        ("SW-02", "Apple Watch SE (2nd Gen 40mm)", "Apple", 24900, 12, 4.7, 3420, "Crash Detection, heart rate alerts, swimproof design.", {"Display": "Retina OLED", "Waterproof": "50m"}, False, True),
        ("SW-03", "Apple Watch Ultra 2 (49mm)", "Apple", 84900, 4, 4.9, 780, "Titanium case, 36-hour battery, precision dual-frequency GPS.", {"Battery": "36 hours", "Case": "Titanium"}, False, False),
        ("SW-04", "Samsung Galaxy Watch 6 (44mm)", "Samsung", 19999, 14, 4.5, 2140, "Sapphire crystal glass, sleep coaching, body composition.", {"Display": "1.5-inch sAMOLED", "OS": "Wear OS"}, True, True),
        ("SW-05", "Samsung Galaxy Watch FE (40mm)", "Samsung", 13999, 16, 4.4, 1120, "Lightweight fitness smartwatch, heart rate & sleep tracking.", {"Display": "1.2-inch sAMOLED", "Waterproof": "5ATM"}, False, False),
        ("SW-06", "Noise ColorFit Pro 5", "Noise", 3499, 25, 4.2, 6420, "1.85-inch AMOLED, Bluetooth calling, 7-day battery.", {"Display": "1.85-inch AMOLED", "Battery": "7 days"}, False, True),
        ("SW-07", "Noise Halo Plus Smartwatch", "Noise", 2999, 22, 4.1, 3190, "1.46-inch round AMOLED, metallic finish, Always-On display.", {"Display": "1.46-inch AMOLED", "Battery": "7 days"}, False, False),
        ("SW-08", "boAt Lunar Peak Smartwatch", "boAt", 2499, 28, 4.1, 4120, "1.45-inch AMOLED, functional crown, Bluetooth calling.", {"Display": "1.45-inch AMOLED", "Battery": "7 days"}, False, False),
        ("SW-09", "boAt Wave Sigma 3", "boAt", 1499, 34, 4.0, 5890, "2.01-inch HD display, turn-by-turn navigation, DIY watch faces.", {"Display": "2.01-inch HD", "Battery": "7 days"}, False, False),
        ("SW-10", "Amazfit GTR 4 New Smartwatch", "Amazfit", 13999, 11, 4.6, 1760, "Dual-band GPS, 12-day battery, 150+ sports modes, Zepp OS.", {"Battery": "12 days", "GPS": "Dual-band"}, True, False),
        ("SW-11", "Amazfit Bip 5 Smartwatch", "Amazfit", 5999, 18, 4.3, 2430, "1.91-inch ultra-large screen, 10-day battery, Alexa built-in.", {"Display": "1.91-inch", "Battery": "10 days"}, False, False),
        ("SW-12", "Amazfit Active Edge", "Amazfit", 9999, 12, 4.4, 670, "Rugged 10ATM water resistance, 16-day battery, 5-satellite GPS.", {"Battery": "16 days", "Waterproof": "10ATM"}, False, False),
        ("SW-13", "Fire-Boltt Phoenix Pro", "Fire-Boltt", 1399, 40, 4.1, 14300, "1.39-inch round display, Bluetooth calling, 120+ sports modes.", {"Display": "1.39-inch", "Battery": "7 days"}, False, True),
        ("SW-14", "Fire-Boltt Invincible Plus", "Fire-Boltt", 2999, 20, 4.2, 3210, "1.43-inch AMOLED, 4GB internal storage for TWS music.", {"Display": "1.43-inch AMOLED", "Storage": "4 GB"}, False, False),
        ("SW-15", "Fire-Boltt Gladiator", "Fire-Boltt", 1799, 30, 4.0, 5400, "1.96-inch display, 60Hz refresh rate, voice assistant.", {"Display": "1.96-inch", "Battery": "7 days"}, False, False),
    ]
    for row in watches:
        items.append(_make(row[0], row[1], "Smartwatches", row[2], row[3], row[4], row[5], row[6], row[7], row[8], row[9], row[10]))

    # 5. Tablets (15)
    tablets = [
        ("TB-01", "Apple iPad 10th Gen (64GB Wi-Fi)", "Apple", 33900, 10, 4.8, 4210, "10.9-inch Liquid Retina, A14 Bionic, landscape 12MP camera.", {"Display": "10.9-inch", "Chip": "A14 Bionic", "Storage": "64 GB"}, True, True),
        ("TB-02", "Apple iPad Air M2 (11-inch 128GB)", "Apple", 56900, 7, 4.9, 1340, "M2 chip, Apple Pencil Pro support, Wi-Fi 6E.", {"Display": "11-inch", "Chip": "Apple M2", "Storage": "128 GB"}, True, False),
        ("TB-03", "Apple iPad Pro M4 (11-inch 256GB)", "Apple", 96900, 4, 4.9, 520, "Ultra Retina XDR Tandem OLED, M4 chip, ultra-thin design.", {"Display": "11-inch OLED", "Chip": "Apple M4", "Storage": "256 GB"}, False, False),
        ("TB-04", "Samsung Galaxy Tab A9+ (128GB)", "Samsung", 18999, 16, 4.5, 3120, "11-inch 90Hz display, 8GB RAM, quad Dolby Atmos speakers.", {"RAM": "8 GB", "Storage": "128 GB", "Display": "11-inch 90Hz"}, True, True),
        ("TB-05", "Samsung Galaxy Tab S9 FE (128GB)", "Samsung", 32999, 11, 4.6, 1890, "S Pen included in box, IP68 water resistant, 10.9-inch 90Hz.", {"RAM": "6 GB", "Storage": "128 GB", "Stylus": "S Pen Included"}, False, True),
        ("TB-06", "Samsung Galaxy Tab S9 (256GB)", "Samsung", 69999, 5, 4.8, 740, "Dynamic AMOLED 2X, Snapdragon 8 Gen 2, IP68 S Pen.", {"RAM": "12 GB", "Storage": "256 GB", "Display": "11-inch AMOLED"}, False, False),
        ("TB-07", "Lenovo Tab M11 with Pen (128GB)", "Lenovo", 15999, 18, 4.3, 2140, "11-inch FHD 90Hz display, quad speakers, Lenovo Tab Pen included.", {"RAM": "8 GB", "Storage": "128 GB", "Display": "11-inch FHD"}, False, True),
        ("TB-08", "Lenovo Tab P12 (256GB)", "Lenovo", 26999, 9, 4.4, 890, "12.7-inch 3K display, JBL quad speakers, 10200mAh battery.", {"RAM": "8 GB", "Storage": "256 GB", "Display": "12.7-inch 3K"}, False, False),
        ("TB-09", "Lenovo Tab Plus (128GB)", "Lenovo", 19999, 12, 4.4, 670, "8 JBL Hi-Fi speakers, built-in kickstand, 11.5-inch 2K display.", {"RAM": "8 GB", "Storage": "128 GB", "Audio": "8x JBL"}, False, False),
        ("TB-10", "Xiaomi Pad 6 (256GB)", "Xiaomi", 26999, 13, 4.7, 4520, "Snapdragon 870, 144Hz 2.8K display, quad Dolby Atmos speakers.", {"RAM": "8 GB", "Storage": "256 GB", "Display": "11-inch 144Hz"}, True, True),
        ("TB-11", "Xiaomi Redmi Pad SE (128GB)", "Xiaomi", 12999, 20, 4.3, 2980, "11-inch FHD+ 90Hz, 8000mAh battery, metallic unibody.", {"RAM": "6 GB", "Storage": "128 GB", "Battery": "8000 mAh"}, False, False),
        ("TB-12", "Xiaomi Redmi Pad Pro 5G (128GB)", "Xiaomi", 22999, 10, 4.5, 1120, "12.1-inch 2.5K 120Hz display, 10000mAh battery, Snapdragon 7s Gen 2.", {"RAM": "8 GB", "Storage": "128 GB", "Battery": "10000 mAh"}, False, False),
        ("TB-13", "OnePlus Pad Go (128GB)", "OnePlus", 18999, 15, 4.5, 2670, "11.35-inch 2.4K ReadFit display, 8000mAh, 33W SUPERVOOC.", {"RAM": "8 GB", "Storage": "128 GB", "Display": "11.35-inch 2.4K"}, False, True),
        ("TB-14", "OnePlus Pad 2 (256GB)", "OnePlus", 39999, 7, 4.7, 940, "Snapdragon 8 Gen 3, 12.1-inch 3K 144Hz display, 67W charging.", {"RAM": "12 GB", "Storage": "256 GB", "Chip": "SD 8 Gen 3"}, True, False),
        ("TB-15", "OnePlus Pad (128GB)", "OnePlus", 32999, 8, 4.6, 1580, "11.61-inch 144Hz LCD, Dimensity 9000, 9510mAh battery.", {"RAM": "8 GB", "Storage": "128 GB", "Battery": "9510 mAh"}, False, False),
    ]
    for row in tablets:
        items.append(_make(row[0], row[1], "Tablets", row[2], row[3], row[4], row[5], row[6], row[7], row[8], row[9], row[10]))

    # 6. Accessories (25)
    accessories = [
        ("AC-01", "Logitech MX Master 3S Wireless Mouse", "Logitech", 8995, 18, 4.8, 3420, "8000 DPI quiet-click ergonomic mouse, MagSpeed scroll wheel.", {"DPI": "8000", "Battery": "70 days"}, True, True),
        ("AC-02", "Logitech K380 Multi-Device Bluetooth Keyboard", "Logitech", 2995, 24, 4.6, 5120, "Compact wireless keyboard for PC, Mac, tablet, and phone.", {"Connectivity": "Bluetooth 3-device"}, False, True),
        ("AC-03", "Logitech Pebble 2 M350s Wireless Mouse", "Logitech", 1795, 30, 4.4, 2190, "Slim silent portable Bluetooth mouse.", {"Battery": "24 months", "Silent": "Yes"}, False, False),
        ("AC-04", "Keychron K2 Wireless Mechanical Keyboard", "Keychron", 7999, 11, 4.7, 1430, "Hot-swappable Gateron Brown switches, Mac & Windows layout.", {"Switches": "Gateron Brown", "Backlight": "RGB"}, True, False),
        ("AC-05", "Dell KB216 Wired USB Keyboard", "Dell", 699, 45, 4.3, 8920, "Full-size quiet chiclet keyboard with numeric keypad.", {"Interface": "USB-A"}, False, True),
        ("AC-06", "Anker 65W GaN 3-Port Fast Charger", "Anker", 2999, 25, 4.7, 2640, "2x USB-C + 1x USB-A compact GaN charger for laptops and phones.", {"Output": "65W PD", "Ports": "3"}, True, True),
        ("AC-07", "Apple 20W USB-C Power Adapter", "Apple", 1699, 38, 4.7, 18400, "Official fast charger for iPhone and iPad.", {"Output": "20W USB-C"}, False, True),
        ("AC-08", "Samsung 25W Super Fast USB-C Adapter", "Samsung", 1199, 42, 4.5, 9120, "Super Fast Charging PD 3.0 wall charger.", {"Output": "25W PD"}, False, False),
        ("AC-09", "Mi 20000mAh 33W Power Bank 3i", "Xiaomi", 2199, 29, 4.4, 11200, "Triple output ports, two-way fast charging, lithium polymer.", {"Capacity": "20000 mAh", "Output": "33W"}, False, True),
        ("AC-10", "Anker PowerCore 10000mAh Slim Power Bank", "Anker", 1899, 26, 4.6, 4310, "Pocket-friendly 10000mAh portable charger with USB-C.", {"Capacity": "10000 mAh", "Weight": "212g"}, False, False),
        ("AC-11", "Ambrane 27000mAh 65W Laptop Power Bank", "Ambrane", 3999, 15, 4.3, 1890, "High-capacity Type-C PD power bank for MacBooks and laptops.", {"Capacity": "27000 mAh", "Output": "65W"}, False, False),
        ("AC-12", "TP-Link UH700 7-Port USB 3.0 Hub", "TP-Link", 2299, 19, 4.4, 1540, "5Gbps transfer speed, 2 fast-charging ports, external adapter.", {"Ports": "7x USB 3.0"}, False, False),
        ("AC-13", "Anker 7-in-1 USB-C Hub Adapter", "Anker", 3499, 21, 4.6, 2890, "4K HDMI, 100W PD pass-through, SD/TF card reader, 2x USB 3.0.", {"HDMI": "4K 30Hz", "PD": "100W"}, False, True),
        ("AC-14", "LG 24-inch Full HD IPS Monitor", "LG", 9499, 10, 4.5, 3210, "Borderless IPS display, 100Hz refresh rate, Reader Mode.", {"Size": "24-inch", "Resolution": "1080p IPS"}, True, True),
        ("AC-15", "Samsung 27-inch QHD IPS Monitor", "Samsung", 18999, 8, 4.6, 1120, "2560x1440 QHD resolution, 100Hz, height-adjustable stand.", {"Size": "27-inch", "Resolution": "QHD"}, False, False),
        ("AC-16", "BenQ GW2480 24-inch Eye-Care Monitor", "BenQ", 10490, 12, 4.6, 4120, "Brightness Intelligence, Low Blue Light, built-in speakers.", {"Size": "24-inch", "Panel": "IPS"}, False, False),
        ("AC-17", "JBL Flip 6 Portable Bluetooth Speaker", "JBL", 9999, 16, 4.7, 5430, "IP67 waterproof & dustproof, 12-hour playtime, PartyBoost.", {"Battery": "12 hours", "Waterproof": "IP67"}, True, True),
        ("AC-18", "boAt Stone 352 10W Bluetooth Speaker", "boAt", 1499, 32, 4.3, 9870, "IPX7 water resistant, TWS feature, 12-hour playback.", {"Output": "10W", "Battery": "12 hours"}, False, True),
        ("AC-19", "Logitech C270 HD Webcam", "Logitech", 1995, 27, 4.3, 6540, "720p HD video calls, built-in noise-reducing mic.", {"Resolution": "720p 30fps"}, False, False),
        ("AC-20", "Logitech Brio 100 Full HD Webcam", "Logitech", 3495, 19, 4.5, 1290, "1080p webcam with auto-light balance and privacy shutter.", {"Resolution": "1080p"}, False, False),
        ("AC-21", "Samsonite Classic 15.6-inch Laptop Backpack", "Samsonite", 3499, 20, 4.6, 2140, "Padded laptop compartment, water-resistant polyester.", {"Fits": "Up to 15.6-inch"}, False, False),
        ("AC-22", "Wildcraft Wiki 15.6-inch Laptop Bag", "Wildcraft", 1299, 35, 4.3, 4780, "Lightweight 28L backpack with cushioned sleeve.", {"Capacity": "28L"}, False, False),
        ("AC-23", "Belkin BoostCharge Braided USB-C Cable (2m)", "Belkin", 999, 50, 4.6, 3890, "Durable double-braided nylon 60W USB-C to USB-C cable.", {"Length": "2 meters", "Power": "60W"}, False, False),
        ("AC-24", "Apple USB-C to Lightning Cable (1m)", "Apple", 1799, 40, 4.7, 7120, "Fast charging and data sync cable for iPhone and AirPods.", {"Length": "1 meter"}, False, False),
        ("AC-25", "Amazon Basics High-Speed HDMI 2.0 Cable", "AmazonBasics", 499, 60, 4.4, 15200, "4K 60Hz braided HDMI cable, 1.8m length.", {"Length": "1.8 meters", "Support": "4K 60Hz"}, False, False),
    ]
    for row in accessories:
        items.append(_make(row[0], row[1], "Accessories", row[2], row[3], row[4], row[5], row[6], row[7], row[8], row[9], row[10]))

    # 7. Cameras & Gaming (20)
    cam_gaming = [
        ("CG-01", "Canon EOS 1500D 24.1MP DSLR Camera", "Canon", 41990, 7, 4.6, 3890, "24.1MP APS-C CMOS sensor, 18-55mm IS II lens, Wi-Fi/NFC.", {"Sensor": "24.1 MP APS-C", "Lens": "18-55mm"}, True, True),
        ("CG-02", "Canon EOS R50 Mirrorless Camera", "Canon", 68990, 5, 4.8, 940, "24.2MP 4K UHD video, Dual Pixel CMOS AF II, RF-S 18-45mm.", {"Sensor": "24.2 MP", "Video": "4K 30p"}, True, False),
        ("CG-03", "Nikon D7500 20.9MP DSLR Camera", "Nikon", 84990, 4, 4.7, 1120, "4K UHD video, 8fps continuous shooting, 18-140mm VR lens.", {"Sensor": "20.9 MP", "Video": "4K UHD"}, False, False),
        ("CG-04", "Sony Alpha ZV-E10 Vlogging Camera", "Sony", 61490, 6, 4.7, 1890, "24.2MP APS-C sensor, directional 3-capsule mic, 16-50mm lens.", {"Sensor": "24.2 MP", "Audio": "3-capsule mic"}, True, True),
        ("CG-05", "GoPro HERO12 Black Action Camera", "GoPro", 37990, 9, 4.7, 1540, "5.3K60 video, HyperSmooth 6.0 stabilization, waterproof 10m.", {"Video": "5.3K60", "Waterproof": "10m"}, False, True),
        ("CG-06", "Logitech StreamCam 1080p 60fps Webcam", "Logitech", 11995, 10, 4.5, 890, "Full HD 60fps USB-C streaming camera with smart auto-framing.", {"Video": "1080p 60fps"}, False, False),
        ("CG-07", "Razer Kiyo Pro Streaming Webcam", "Razer", 9499, 8, 4.5, 640, "Adaptive light sensor, uncompressed 1080p 60fps, HDR.", {"Video": "1080p 60fps HDR"}, False, False),
        ("CG-08", "HyperX Alloy Origins Core Mechanical Keyboard", "HyperX", 8490, 12, 4.7, 2130, "Tenkeyless aircraft-grade aluminum body, HyperX Red switches.", {"Switches": "HyperX Red", "Layout": "TKL"}, False, True),
        ("CG-09", "Razer BlackWidow V3 Mechanical Gaming Keyboard", "Razer", 9999, 9, 4.6, 1780, "Razer Green clicky switches, Chroma RGB, ergonomic wrist rest.", {"Switches": "Razer Green", "RGB": "Chroma"}, False, False),
        ("CG-10", "Redragon K552 Kumara Mechanical Keyboard", "Redragon", 2499, 24, 4.4, 7890, "Compact 87-key tenkeyless backlit mechanical gaming keyboard.", {"Switches": "Outemu Blue", "Layout": "87-key"}, False, True),
        ("CG-11", "Logitech G502 HERO Gaming Mouse", "Logitech", 4295, 21, 4.7, 8910, "25K HERO sensor, 11 programmable buttons, tunable weights.", {"DPI": "25600", "Buttons": "11"}, True, True),
        ("CG-12", "Razer DeathAdder Essential Gaming Mouse", "Razer", 1399, 30, 4.4, 9450, "6400 DPI optical sensor, ergonomic form factor, 5 buttons.", {"DPI": "6400", "Buttons": "5"}, False, True),
        ("CG-13", "Logitech G304 Lightspeed Wireless Gaming Mouse", "Logitech", 2995, 18, 4.6, 5420, "12000 DPI HERO sensor, 250-hour battery life, 1ms wireless.", {"DPI": "12000", "Battery": "250 hours"}, False, False),
        ("CG-14", "HyperX Cloud Stinger 2 Gaming Headset", "HyperX", 3490, 17, 4.4, 2410, "DTS Headphone:X Spatial Audio, 50mm drivers, swivel-to-mute mic.", {"Drivers": "50 mm", "Audio": "DTS Spatial"}, False, False),
        ("CG-15", "Razer BlackShark V2 X Gaming Headset", "Razer", 3999, 15, 4.5, 4320, "TriForce 50mm drivers, 7.1 surround sound, lightweight 240g.", {"Drivers": "50 mm", "Weight": "240g"}, False, True),
        ("CG-16", "Sony DualSense Wireless Controller (PS5)", "Sony", 5990, 14, 4.8, 6120, "Haptic feedback, adaptive triggers, built-in mic, USB-C.", {"Compatibility": "PS5 / PC", "Haptics": "Yes"}, True, True),
        ("CG-17", "Microsoft Xbox Wireless Controller", "Microsoft", 5290, 16, 4.7, 5490, "Textured grip, hybrid D-pad, Bluetooth & Xbox Wireless.", {"Compatibility": "Xbox / PC / Mobile"}, False, True),
        ("CG-18", "Cosmic Byte Ares Wireless Gamepad", "Cosmic Byte", 1699, 25, 4.3, 4120, "2.4GHz wireless PC controller, dual vibration, 12h battery.", {"Compatibility": "PC", "Wireless": "2.4 GHz"}, False, False),
        ("CG-19", "LG UltraGear 27-inch 144Hz Gaming Monitor", "LG", 19999, 8, 4.7, 2890, "1ms MBR, AMD FreeSync Premium, HDR10, 27-inch IPS.", {"Refresh Rate": "144Hz", "Response": "1ms"}, True, True),
        ("CG-20", "Acer Nitro VG240Y 24-inch 180Hz Gaming Monitor", "Acer", 11499, 12, 4.5, 3140, "180Hz IPS panel, 0.5ms VRB, AMD FreeSync, 2x HDMI + DP.", {"Refresh Rate": "180Hz", "Response": "0.5ms"}, False, False),
    ]
    for row in cam_gaming:
        items.append(_make(row[0], row[1], "Cameras & Gaming", row[2], row[3], row[4], row[5], row[6], row[7], row[8], row[9], row[10]))

    # 8. Smart TVs (15)
    smart_tvs = [
        ("TV-01", "Samsung 55-inch Crystal 4K UHD Smart TV", "Samsung", 43990, 9, 4.6, 4210, "Crystal Processor 4K, HDR10+, Tizen OS, 3x HDMI.", {"Size": "55-inch", "Resolution": "4K UHD"}, True, True),
        ("TV-02", "Samsung 43-inch Full HD Smart LED TV", "Samsung", 24990, 14, 4.4, 3190, "PurColor, Ultra Clean View, built-in voice assistant.", {"Size": "43-inch", "Resolution": "1080p"}, False, True),
        ("TV-03", "LG 55-inch 4K Ultra HD Smart WebOS TV", "LG", 44990, 8, 4.7, 2980, "alpha5 AI Processor 4K, Magic Remote, Dolby Audio.", {"Size": "55-inch", "Resolution": "4K UHD"}, True, True),
        ("TV-04", "LG 43-inch 4K UHD AI ThinQ Smart TV", "LG", 31990, 12, 4.5, 2140, "WebOS 23, Filmmaker Mode, Game Optimizer.", {"Size": "43-inch", "Resolution": "4K UHD"}, False, False),
        ("TV-05", "Sony Bravia 55-inch 4K Ultra HD Google TV", "Sony", 57990, 6, 4.8, 3650, "X1 4K Processor, Dolby Vision & Atmos, Google TV.", {"Size": "55-inch", "Resolution": "4K Google TV"}, True, True),
        ("TV-06", "Sony Bravia 43-inch 4K Google TV", "Sony", 39990, 10, 4.7, 2430, "4K X-Reality PRO, Motionflow XR, Apple AirPlay.", {"Size": "43-inch", "Resolution": "4K Google TV"}, False, False),
        ("TV-07", "Xiaomi X Series 50-inch 4K Google TV", "Xiaomi", 31999, 15, 4.4, 5120, "Dolby Vision, 30W Dolby Audio speakers, PatchWall.", {"Size": "50-inch", "Resolution": "4K UHD"}, False, True),
        ("TV-08", "Xiaomi A Series 32-inch HD Ready Smart TV", "Xiaomi", 12499, 24, 4.2, 8430, "Bezel-less design, Google TV, 20W speakers.", {"Size": "32-inch", "Resolution": "720p HD"}, False, True),
        ("TV-09", "OnePlus Y1S Pro 43-inch 4K Smart TV", "OnePlus", 25999, 11, 4.4, 3890, "Gamma Engine, Dolby Audio 24W, OxygenPlay.", {"Size": "43-inch", "Resolution": "4K UHD"}, False, False),
        ("TV-10", "OnePlus U1S 55-inch 4K LED Smart TV", "OnePlus", 39999, 7, 4.5, 1980, "Dynaudio 30W speakers, HDR10+, hands-free voice control.", {"Size": "55-inch", "Resolution": "4K UHD"}, False, False),
        ("TV-11", "TCL 55-inch QLED 4K Google TV", "TCL", 36990, 9, 4.5, 1640, "Quantum Dot 4K display, Dolby Vision Atmos, 120Hz DLG.", {"Size": "55-inch", "Panel": "QLED 4K"}, True, False),
        ("TV-12", "TCL 43-inch Metallic Bezel-Less 4K TV", "TCL", 22990, 16, 4.3, 2110, "HDR10, 24W Dolby Audio, Google Assistant.", {"Size": "43-inch", "Resolution": "4K UHD"}, False, False),
        ("TV-13", "Hisense 55-inch Tornado 4K QLED TV", "Hisense", 35990, 8, 4.4, 1320, "JBL 61W 2.1ch speaker system, Dolby Vision IQ.", {"Size": "55-inch", "Panel": "QLED 4K"}, False, False),
        ("TV-14", "Hisense 43-inch 4K Google TV", "Hisense", 21990, 13, 4.2, 1540, "Dolby Vision, DTS Virtual:X, bezel-less display.", {"Size": "43-inch", "Resolution": "4K UHD"}, False, False),
        ("TV-15", "LG 65-inch OLED evo 4K Smart TV", "LG", 149990, 3, 4.9, 640, "Self-lit OLED evo pixels, alpha9 AI Processor, 120Hz G-Sync.", {"Size": "65-inch", "Panel": "OLED 4K"}, True, False),
    ]
    for row in smart_tvs:
        items.append(_make(row[0], row[1], "Smart TVs", row[2], row[3], row[4], row[5], row[6], row[7], row[8], row[9], row[10]))

    return items


CATALOG_PRODUCTS = build_catalog()
