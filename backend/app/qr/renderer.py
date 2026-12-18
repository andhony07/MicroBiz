"""QR image, branded center-logo, A4 poster, and counter stand renderer."""

import io
from decimal import Decimal
from pathlib import Path
from typing import Literal, Optional

import qrcode
from PIL import Image, ImageDraw, ImageFont
from qrcode.constants import ERROR_CORRECT_H, ERROR_CORRECT_M


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        ["C:/Windows/Fonts/segoeuib.ttf", "C:/Windows/Fonts/arialbd.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
        if bold
        else ["C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]
    )
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def render_qr_png(
    *,
    upi_uri: str,
    brand_color: str = "#0F172A",
    logo_path: Optional[str] = None,
    include_logo: bool = True,
    box_size: int = 12,
) -> bytes:
    """Render a scannable QR code PNG with optional centered store logo."""
    ec_level = ERROR_CORRECT_H if (include_logo and logo_path and Path(logo_path).exists()) else ERROR_CORRECT_M
    qr = qrcode.QRCode(
        version=None,
        error_correction=ec_level,
        box_size=box_size,
        border=4,
    )
    qr.add_data(upi_uri)
    qr.make(fit=True)

    qr_img = qr.make_image(fill_color=brand_color, back_color="white").convert("RGBA")

    if include_logo and logo_path and Path(logo_path).exists():
        try:
            logo = Image.open(logo_path).convert("RGBA")
            qr_w, qr_h = qr_img.size
            max_logo_size = int(min(qr_w, qr_h) * 0.22)
            logo.thumbnail((max_logo_size, max_logo_size), Image.Resampling.LANCZOS)

            # White rounded backing behind logo for clean scan reliability
            pad = 10
            bg_size = (logo.width + pad * 2, logo.height + pad * 2)
            backing = Image.new("RGBA", bg_size, (255, 255, 255, 255))
            pos = ((qr_w - bg_size[0]) // 2, (qr_h - bg_size[1]) // 2)
            qr_img.paste(backing, pos)
            logo_pos = ((qr_w - logo.width) // 2, (qr_h - logo.height) // 2)
            qr_img.paste(logo, logo_pos, logo)
        except Exception:
            pass  # Fall back to clean QR without logo if logo file is unreadable

    buf = io.BytesIO()
    qr_img.convert("RGB").save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def render_printable_layout(
    *,
    layout: Literal["a4_poster", "counter_stand"],
    store_name: str,
    beneficiary_name: str,
    upi_id: str,
    upi_uri: str,
    fixed_amount: Optional[Decimal] = None,
    brand_color: str = "#0F172A",
    logo_path: Optional[str] = None,
    include_logo: bool = True,
) -> bytes:
    """Render a printable A4 poster or counter QR stand as high-resolution PNG."""
    if layout == "a4_poster":
        width, height = 1240, 1754  # 150 DPI A4
        qr_target_size = 760
        title_size, sub_size, body_size = 64, 34, 28
    else:
        width, height = 900, 1200  # 4x6 counter stand @ ~200 DPI
        qr_target_size = 560
        title_size, sub_size, body_size = 46, 26, 22

    canvas = Image.new("RGB", (width, height), "#F8FAFC")
    draw = ImageDraw.Draw(canvas)

    # Header banner
    header_h = int(height * 0.17)
    draw.rectangle([(0, 0), (width, header_h)], fill=brand_color)

    font_title = _load_font(title_size, bold=True)
    font_sub = _load_font(sub_size, bold=True)
    font_body = _load_font(body_size, bold=False)

    draw.text((width // 2, header_h // 2 - 14), store_name, fill="#FFFFFF", font=font_title, anchor="mm")
    draw.text((width // 2, header_h // 2 + title_size // 2 + 10), "SCAN & PAY WITH ANY UPI APP", fill="#CBD5E1", font=font_body, anchor="mm")

    # Card container
    card_margin = int(width * 0.08)
    card_top = header_h + 50
    card_bottom = height - 110
    draw.rounded_rectangle(
        [(card_margin, card_top), (width - card_margin, card_bottom)],
        radius=28,
        fill="#FFFFFF",
        outline="#E2E8F0",
        width=3,
    )

    qr_bytes = render_qr_png(
        upi_uri=upi_uri,
        brand_color=brand_color,
        logo_path=logo_path,
        include_logo=include_logo,
        box_size=14,
    )
    qr_img = Image.open(io.BytesIO(qr_bytes)).resize(
        (qr_target_size, qr_target_size), Image.Resampling.NEAREST
    )
    qr_x = (width - qr_target_size) // 2
    qr_y = card_top + 60
    canvas.paste(qr_img, (qr_x, qr_y))

    info_y = qr_y + qr_target_size + 55
    draw.text(
        (width // 2, info_y),
        f"Beneficiary: {beneficiary_name}",
        fill="#0F172A",
        font=font_sub,
        anchor="mm",
    )
    draw.text(
        (width // 2, info_y + 48),
        f"UPI ID: {upi_id}",
        fill="#334155",
        font=font_body,
        anchor="mm",
    )

    if fixed_amount is not None:
        draw.text(
            (width // 2, info_y + 102),
            f"Fixed Amount: INR {fixed_amount:.2f}",
            fill="#047857",
            font=font_sub,
            anchor="mm",
        )

    draw.text(
        (width // 2, height - 55),
        "Powered by PayTrack  |  Verify beneficiary name in your UPI app before paying",
        fill="#64748B",
        font=_load_font(max(16, body_size - 8), bold=False),
        anchor="mm",
    )

    buf = io.BytesIO()
    canvas.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def decode_qr_image(png_bytes: bytes) -> list[str]:
    """Decode QR payloads directly from PNG bytes using zxing-cpp."""
    import zxingcpp

    with Image.open(io.BytesIO(png_bytes)) as img:
        results = zxingcpp.read_barcodes(img)
    return [r.text for r in results if getattr(r, "text", None)]
