import streamlit as st
from io import BytesIO
import io, zipfile, requests
from pixelbin import PixelbinClient, PixelbinConfig
import qrcode
from PIL import Image
from utils.watermark import upload_to_pixelbin
from utils.watermark import build_transform_url
from utils.helpers import download_with_poll
from utils.bayut import extract_bayut_fields
from utils.bayut import extract_gallery_images_bayut
from utils.pf import extract_gallery_images_propertyfinder
from utils.pf import extract_propertyfinder_fields

st.title("ScraperMapper")

platform = st.sidebar.radio("Choose Platform", ["Bayut", "PropertyFinder"])

def watermark_ui_and_process(gallery):
    """
    UI for PixelBin settings and processing. Returns list of processed metadata dicts.
    """
    st.markdown("### PixelBin Watermark Remover:")
    api_token = st.text_input("PixelBin API Token (paste here)", type="password")
    col1, col2, col3 = st.columns([1,1,1])
    with col1:
        remove_text = st.checkbox("Remove text watermark", value=True, key="rm_text")
    with col2:
        remove_logo = st.checkbox("Remove logo watermark", value=True, key="rm_logo")
    with col3:
        out_format = st.selectbox("Output format", ["png", "jpg", "webp"], index=0, key="out_fmt")

    # Initialize stop flag in session state
    if "stop_processing" not in st.session_state:
        st.session_state.stop_processing = False

    # Buttons
    colA, colB = st.columns([1,1])
    with colA:
        process_clicked = st.button("▶️ Process watermarks")
    with colB:
        stop_clicked = st.button("⏹ Cancel Processing")

    if stop_clicked:
        st.session_state.stop_processing = True

    processed_meta = []

    if process_clicked:
        if not api_token:
            st.error("PixelBin API token is required to process images.")
            return []

        # Reset stop flag before starting
        st.session_state.stop_processing = False

        # init pixelbin client
        config = PixelbinConfig({
            "domain": "https://api.pixelbin.io",
            "apiSecret": api_token
        })
        client = PixelbinClient(config=config)

        if not gallery:
            st.warning("No gallery images to process.")
            return []

        zip_buffer = BytesIO()
        with zipfile.ZipFile(zip_buffer, "w") as zf:
            for i, url in enumerate(gallery, start=1):
                if st.session_state.stop_processing:
                    st.warning("⏹ Processing stopped by user.")
                    break

                with st.spinner(f"Processing {i}/{len(gallery)}..."):
                    try:
                        # 1) upload original (so transforms work on a PixelBin asset)
                        uploaded_url = upload_to_pixelbin(client, url)
                        if not uploaded_url:
                            raise RuntimeError("Upload to PixelBin failed (no URL returned).")

                        # 2) build transform url
                        transformed_url = build_transform_url(
                            uploaded_url,
                            remove_text=remove_text,
                            remove_logo=remove_logo,
                            out_format=out_format
                        )

                        # 3) poll & download transformed image
                        fname = f"cleaned_{i}.{out_format}"
                        _, file_bytes = download_with_poll(transformed_url, fname)
                        img_bytes = file_bytes.getvalue()

                        # 4) show image + download button
                        st.image(img_bytes, caption=fname, width="stretch")
                        st.download_button(
                            label=f"⬇️ Download {fname}",
                            data=io.BytesIO(img_bytes).getvalue(),
                            file_name=fname,
                            mime=f"image/{out_format}"
                        )

                        # 5) add to zip
                        zf.writestr(fname, img_bytes)

                        processed_meta.append({
                            "index": i,
                            "original_url": url,
                            "uploaded_url": uploaded_url,
                            "transformed_url": transformed_url,
                            "filename": fname,
                            "status": "ok"
                        })
                    except Exception as e:
                        st.error(f"❌ Failed to process image {url}: {e}")
                        processed_meta.append({
                            "index": i,
                            "original_url": url,
                            "uploaded_url": None,
                            "transformed_url": None,
                            "filename": None,
                            "status": f"error: {e}"
                        })

        # make ZIP available if at least one OK file added
        if any(p.get("status") == "ok" for p in processed_meta):
            zip_buffer.seek(0)
            st.download_button(
                label="📥 Download All Images (ZIP)",
                data=zip_buffer.getvalue(),
                file_name="processed_images.zip",
                mime="application/zip"
            )

    return processed_meta


if platform == "Bayut":
    uploaded_file = st.file_uploader("Upload saved Bayut .txt file", type=["txt","html"])
    if uploaded_file:
        html = uploaded_file.read().decode("utf-8", errors="ignore")

        # --- Text fields ---
        fields = extract_bayut_fields(html)
        st.subheader("Extracted Property Fields:")
        st.json(fields)

        # ✅ Trakheesi QR Code if link exists
        trakheesi_url = fields.get("Trakheesi Permit Link")
        if trakheesi_url:
            st.subheader("Trakheesi QR Code")
            try:
                logo_img = Image.open("trakheesi-logo.png")
            except FileNotFoundError:
                st.warning("Logo file 'trakheesi-logo.png' not found. Showing QR without logo.")
                logo_img = None

            qr = qrcode.QRCode(
                version=1,
                error_correction=qrcode.constants.ERROR_CORRECT_H,
                box_size=10,
                border=1,
            )
            qr.add_data(trakheesi_url)
            qr.make(fit=True)

            qr_img = qr.make_image(fill_color="black", back_color="white").convert("RGB")

            if logo_img:
                qr_width, qr_height = qr_img.size
                logo_size = min(qr_width, qr_height) // 5
                logo_img = logo_img.resize((logo_size, logo_size))
                logo_position = ((qr_width - logo_size) // 2, (qr_height - logo_size) // 2)
                qr_img.paste(logo_img, logo_position, logo_img.convert("RGBA"))

            img_bytes = io.BytesIO()
            qr_img.save(img_bytes, format="PNG")
            img_bytes.seek(0)

            st.image(img_bytes, caption="Trakheesi QR Code", width=300)
            st.download_button(
                label="⬇️ Download Trakheesi QR Code",
                data=img_bytes,
                file_name="Trakheesi-QR_Code.png",
                mime="image/png",
            )

        # Gallery extraction (unchanged)
        gallery = extract_gallery_images_bayut(html)
        st.subheader(f"Gallery images found: {len(gallery)}")
        if gallery:
            cols = st.columns(5)
            for i, url in enumerate(gallery[:10]):
                with cols[i % 5]:
                    st.image(url, width=120)

            with st.expander("All image URLs"):
                st.code("\n".join(gallery), language="text")

            # --- RAW ZIP DOWNLOAD ---
            if st.button("📦 Download All Images as ZIP"):
                buf = io.BytesIO()
                with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
                    for i, url in enumerate(gallery, 1):
                        ext = ".webp" if url.lower().endswith(".webp") else ".jpg"
                        fname = f"image_{i:02d}{ext}"
                        try:
                            r = requests.get(url, timeout=20)
                            r.raise_for_status()
                            zf.writestr(fname, r.content)
                        except Exception as e:
                            st.warning(f"Failed: {url} — {e}")
                buf.seek(0)
                st.download_button(
                    "⬇️ Download gallery.zip",
                    data=buf,
                    file_name="gallery.zip",
                    mime="application/zip",
                )        

        # ---------- Watermark processing ----------
        watermark_meta = watermark_ui_and_process(gallery)


elif platform == "PropertyFinder":
    uploaded = st.file_uploader("Upload PropertyFinder HTML (.txt / .html)", type=["txt","html"])
    if uploaded:
        html = uploaded.read().decode("utf-8", errors="ignore")

        fields = extract_propertyfinder_fields(html)
        st.subheader("📑 Extracted Property Fields")
        st.json(fields)

        # ✅ Generate QR Code if Trakheesi Permit link exists
        trakheesi_url = fields.get("Trakheesi Permit")
        if trakheesi_url:
            st.subheader("Trakheesi QR Code")
            try:
                logo_img = Image.open("trakheesi-logo.png")
            except FileNotFoundError:
                st.warning("Logo file 'trakheesi-logo.png' not found. Showing QR without logo.")
                logo_img = None

            qr = qrcode.QRCode(
                version=1,
                error_correction=qrcode.constants.ERROR_CORRECT_H,
                box_size=10,
                border=1,
            )
            qr.add_data(trakheesi_url)
            qr.make(fit=True)

            qr_img = qr.make_image(fill_color="black", back_color="white").convert("RGB")

            if logo_img:
                qr_width, qr_height = qr_img.size
                logo_size = min(qr_width, qr_height) // 5
                logo_img = logo_img.resize((logo_size, logo_size))
                logo_position = ((qr_width - logo_size) // 2, (qr_height - logo_size) // 2)
                qr_img.paste(logo_img, logo_position, logo_img.convert("RGBA"))

            img_bytes = io.BytesIO()
            qr_img.save(img_bytes, format="PNG")
            img_bytes.seek(0)

            st.image(img_bytes, caption="Trakheesi QR Code", width=300)
            st.download_button(
                label="⬇️ Download Trakheesi QR Code",
                data=img_bytes,
                file_name="Trakheesi-QR_Code.png",
                mime="image/png",
            )

        # Gallery extraction (unchanged)
        gallery = extract_gallery_images_propertyfinder(html)
        st.subheader(f"Gallery images found: {len(gallery)}")
        if gallery:
            cols = st.columns(5)
            for i, url in enumerate(gallery[:10]):
                with cols[i % 5]:
                    st.image(url, width=120)

            with st.expander("All image URLs"):
                st.code("\n".join(gallery), language="text")

            # --- RAW ZIP DOWNLOAD ---
            if st.button("📦 Download All Images as ZIP"):
                buf = io.BytesIO()
                with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
                    for i, url in enumerate(gallery, 1):
                        ext = ".webp" if url.lower().endswith(".webp") else ".jpg"
                        fname = f"image_{i:02d}{ext}"
                        try:
                            r = requests.get(url, timeout=20)
                            r.raise_for_status()
                            zf.writestr(fname, r.content)
                        except Exception as e:
                            st.warning(f"Failed: {url} — {e}")
                buf.seek(0)
                st.download_button(
                    "⬇️ Download gallery.zip",
                    data=buf,
                    file_name="gallery.zip",
                    mime="application/zip",
                )

        # ---------- Watermark processing ----------
        watermark_meta = watermark_ui_and_process(gallery)
        