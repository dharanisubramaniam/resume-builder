import json

import streamlit as st
from docx import Document
from fpdf import FPDF
from groq import Groq
from pypdf import PdfReader
import pypdfium2

MODEL = "openai/gpt-oss-120b"
FIELDS = {
    "name": "Full name",
    "contact": "Email and phone",
    "summary": "Summary",
    "education": "Education",
    "skills": "Skills",
    "experience": "Experience and projects",
    "other": "Other (certifications, achievements)",
}


def get_client():
    return Groq(api_key=st.secrets["GROQ_API_KEY"])


def ask_ai(instructions, current):
    """Send the resume to the AI and get all the fields back."""
    prompt = (
        f"{instructions}\nDo not invent facts. Return JSON with exactly these keys: "
        f"{', '.join(FIELDS)}. Every value must be a plain string. Use '- ' for bullets.\n\n"
        f"Current resume:\n{json.dumps(current)}"
    )
    reply = get_client().chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": prompt}],
        response_format={"type": "json_object"},
    )
    return json.loads(reply.choices[0].message.content)


def current_fields():
    return {key: st.session_state.get(key, "") for key in FIELDS}


def fill_fields(values):
    for key in FIELDS:
        st.session_state[key] = str(values.get(key, st.session_state.get(key, "")))


def read_file(file):
    if file.name.lower().endswith(".pdf"):
        return "\n".join(page.extract_text() or "" for page in PdfReader(file).pages)
    doc = Document(file)
    lines = [p.text for p in doc.paragraphs]
    lines += [cell.text for t in doc.tables for row in t.rows for cell in row.cells]
    return "\n".join(lines)


# Button actions (these run before the page is redrawn)
def start_blank():
    st.session_state.step = 0
    fill_fields({key: "" for key in FIELDS})
    st.session_state.page = "form"


def start_from_upload():
    try:
        text = read_file(st.session_state.upload)
        if not text.strip():
            st.session_state.error = "No text found. Scanned resumes are not supported."
            return
        values = ask_ai("Copy this resume into the fields without rewriting it:\n" + text, {})
        fill_fields({key: values.get(key, "") for key in FIELDS})
        st.session_state.page = "form"
        st.session_state.step = 0
    except Exception as error:
        st.session_state.error = f"Could not read the resume: {error}"


LANGUAGES = {"English": "en", "Tamil": "ta", "Hindi": "hi"}


def apply_voice(key):
    number = st.session_state.get("round", 0)
    audio = st.session_state[f"voice_{key}_{number}"]
    try:
        speech = get_client().audio.transcriptions.create(
            file=("voice.wav", audio.getvalue()),
            model="whisper-large-v3",
            language=LANGUAGES[st.session_state.get("voice_language", "English")],
        )
        prompt = (
            f"Update the '{FIELDS[key]}' box of a resume using the spoken words. "
            "Keep existing text unless asked to change it. Do not invent facts. "
            "The speech may be in Tamil, Hindi or English. Always write the result in English. "
            'Return JSON like {"value": "plain text"}.\n\n'
            f"Existing text: {st.session_state.get(key, '')}\nSpoken words: {speech.text}"
        )
        reply = get_client().chat.completions.create(
            model=MODEL,
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
        )
        st.session_state[key] = str(json.loads(reply.choices[0].message.content)["value"])
        st.session_state.round = number + 1  # gives a fresh recorder
    except Exception as error:
        st.session_state.error = f"Voice input failed: {error}"


def move(change):
    step = st.session_state.get("step", 0) + change
    if step < 0:
        st.session_state.page = "home"
    elif step >= len(FIELDS):
        go_to_templates()
    else:
        st.session_state.step = step


def improve_resume():
    try:
        fill_fields(ask_ai("Improve the wording and write a short summary.", current_fields()))
    except Exception as error:
        st.session_state.error = f"Could not improve the resume: {error}"


# name: (font, accent colour, coloured header band, centred header)
TEMPLATES = {
    "Classic": ("Times", (0, 0, 0), False, True),
    "Modern": ("Helvetica", (56, 55, 154), True, False),
    "Minimal": ("Helvetica", (15, 118, 110), False, False),
}


def make_pdf(data, template):
    font, accent, band, centred = TEMPLATES[template]
    pdf = FPDF()
    pdf.set_margins(18, 16, 18)
    pdf.add_page()

    def clean(text):
        for old, new in {"₹": "Rs.", "’": "'", "–": "-", "—": "-", "•": "-", "‑": "-"}.items():
            text = text.replace(old, new)
        return text.encode("latin-1", "replace").decode("latin-1")

    def write(text, size, style="", colour=(30, 30, 30), align="L"):
        pdf.set_font(font, style, size)
        pdf.set_text_color(*colour)
        pdf.multi_cell(0, size * 0.55, clean(text), align=align, new_x="LMARGIN", new_y="NEXT")

    align = "C" if centred else "L"
    if band:
        pdf.set_fill_color(*accent)
        pdf.rect(0, 0, 210, 40, style="F")
        write(data["name"], 24, "B", (255, 255, 255))
        write(data["contact"], 11, "", (255, 255, 255))
        pdf.set_y(max(pdf.get_y() + 4, 44))
    else:
        write(data["name"], 24, "B", accent, align)
        write(data["contact"], 11, align=align)

    for key in ["summary", "education", "skills", "experience", "other"]:
        if data[key].strip():
            pdf.ln(4)
            write("Other" if key == "other" else FIELDS[key], 14, "B", accent)
            if template == "Classic":
                pdf.line(18, pdf.get_y(), 192, pdf.get_y())
                pdf.ln(2)
            write(data[key], 11)
    return bytes(pdf.output())


def show_preview(pdf_bytes):
    for page in pypdfium2.PdfDocument(pdf_bytes):
        st.image(page.render(scale=2).to_pil(), use_container_width=True)


# Page changes. Streamlit forgets boxes that are not on screen, so save them first.
def go_to_templates():
    st.session_state.saved = current_fields()
    st.session_state.page = "templates"


def back_to_form():
    fill_fields(st.session_state.saved)
    st.session_state.page = "form"


STYLE = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700&display=swap');
.stApp {
  background:
    url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 1440 260' preserveAspectRatio='none'%3E%3Cpath fill='%232f1b7c' d='M0 160Q180 60 360 150T720 130T1080 120T1440 90V260H0Z'/%3E%3Cpath fill='%23220f5c' d='M0 220Q240 130 480 200T960 190T1440 180V260H0Z'/%3E%3C/svg%3E") bottom / 100% 30vh no-repeat fixed,
    radial-gradient(#ffffff55 1px, transparent 1.5px) 0 0 / 97px 89px,
    radial-gradient(#ffffff33 1px, transparent 1.5px) 40px 30px / 61px 71px,
    linear-gradient(#38379a, #3a3a9e 55%, #2b1a78) fixed;
}
html, body, .stApp, button, input, textarea { font-family: 'Inter', sans-serif; }
header[data-testid="stHeader"] { background: transparent; }
.hero { text-align: center; padding: 1rem 0 2rem; }
.hero p { color: #c9c7f2; font-size: 1.1rem; margin: 0; }
.hero h1 { color: #d9d7fb; font-size: clamp(2.2rem, 6vw, 3.6rem); font-weight: 700;
  letter-spacing: -0.03em; line-height: 1.1; }
[data-testid="stVerticalBlockBorderWrapper"] h3 { text-align: center; }
[data-testid="stFileUploaderDropzone"], textarea, input { background: #241765 !important; }
.stButton button, .stDownloadButton button { width: 100%; border-radius: 14px;
  background: #ffffff1f; border: 1px solid #ffffff40; color: #fff; }
.stButton button[kind="primary"] { background: #e4e2ff; color: #25166a; border: none; }
.stButton button:disabled { opacity: 0.45; }
</style>
"""


st.set_page_config(page_title="AI Resume Builder", page_icon="📄")
st.markdown(STYLE, unsafe_allow_html=True)
for key in FIELDS:  # stops Streamlit forgetting boxes on other pages
    if key in st.session_state:
        st.session_state[key] = st.session_state[key]
if st.session_state.get("page", "home") == "home":
    st.markdown(
        '<div class="hero"><p>Meet your resume builder</p>'
        "<h1>Tell your story by typing or talking</h1></div>",
        unsafe_allow_html=True,
    )
else:
    st.title("Your resume")
if "error" in st.session_state:
    st.error(st.session_state.pop("error"))

page = st.session_state.get("page", "home")
if page == "home":
    left, right = st.columns(2)
    with left.container(border=True):
        st.subheader("Upload and edit")
        st.write("Bring a PDF or Word resume.")
        upload = st.file_uploader("PDF or Word resume", type=["pdf", "docx"], key="upload")
        st.button("Edit my resume", on_click=start_from_upload, disabled=upload is None, type="primary")
    with right.container(border=True):
        st.subheader("Start blank")
        st.write("Build a new resume by typing or speaking.")
        st.button("Start blank", on_click=start_blank, type="primary")
elif page == "form":
    step = st.session_state.get("step", 0)
    key, label = list(FIELDS.items())[step]
    st.progress((step + 1) / len(FIELDS), text=f"Step {step + 1} of {len(FIELDS)}")

    if key in ("name", "contact"):
        st.text_input(label, key=key)
    else:
        st.text_area(label, key=key, height=220)

    number = st.session_state.get("round", 0)
    st.session_state.voice_language = st.session_state.get("voice_language", "English")
    st.selectbox("Voice language", list(LANGUAGES), key="voice_language")
    audio = st.audio_input("Or speak it", key=f"voice_{key}_{number}")
    st.button("Apply voice input", on_click=apply_voice, args=(key,), disabled=audio is None)

    last = step == len(FIELDS) - 1
    if last:
        st.button("✨ Improve whole resume with AI", on_click=improve_resume)

    missing = not st.session_state.get("name", "").strip()
    previous, following = st.columns(2)
    previous.button("Previous", on_click=move, args=(-1,))
    following.button(
        "Next: choose a template" if last else "Next",
        on_click=move, args=(1,), disabled=missing, type="primary",
    )
    if missing:
        st.info("Enter your name to continue.")
else:
    st.button("Previous", on_click=back_to_form)
    st.write("Choose a template")
    for column, template in zip(st.columns(len(TEMPLATES)), TEMPLATES):
        column.button(template, on_click=lambda t=template: st.session_state.update(template=t))
    chosen = st.session_state.get("template")
    if chosen:
        pdf_bytes = make_pdf(st.session_state.saved, chosen)
        st.subheader(f"{chosen} preview")
        show_preview(pdf_bytes)
        st.download_button("Download PDF", pdf_bytes, "resume.pdf", "application/pdf")