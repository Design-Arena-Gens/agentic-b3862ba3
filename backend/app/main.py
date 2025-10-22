from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from PIL import Image
import io
import base64
import os
from openai import OpenAI
import aiosmtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.image import MIMEImage
from dotenv import load_dotenv

load_dotenv()

app = FastAPI()

# Disable CORS. Do not remove this for full-stack development.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Allows all origins
    allow_credentials=True,
    allow_methods=["*"],  # Allows all methods
    allow_headers=["*"],  # Allows all headers
)

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY", ""))

def create_thumbnail(image_bytes: bytes, size=(300, 300)) -> bytes:
    img = Image.open(io.BytesIO(image_bytes))
    img.thumbnail(size, Image.Resampling.LANCZOS)
    thumb_io = io.BytesIO()
    img.save(thumb_io, format=img.format or 'JPEG')
    thumb_io.seek(0)
    return thumb_io.read()

async def generate_caption(text_input: str, has_image: bool) -> str:
    try:
        if not os.getenv("OPENAI_API_KEY"):
            return f"AI Caption: {text_input[:100]}... (AI caption generation requires OpenAI API key)"
        
        prompt = f"Generate an engaging social media caption for the following content: {text_input}"
        if has_image:
            prompt += " (This post includes an image)"
        
        response = client.chat.completions.create(
            model="gpt-3.5-turbo",
            messages=[
                {"role": "system", "content": "You are a creative social media caption writer. Generate engaging, concise captions."},
                {"role": "user", "content": prompt}
            ],
            max_tokens=150
        )
        return response.choices[0].message.content.strip()
    except Exception as e:
        return f"AI-generated caption based on: {text_input[:100]}..."

async def send_email(recipient_email: str, caption: str, thumbnail_bytes: bytes = None, original_text: str = ""):
    try:
        smtp_host = os.getenv("SMTP_HOST", "smtp.gmail.com")
        smtp_port = int(os.getenv("SMTP_PORT", "587"))
        smtp_user = os.getenv("SMTP_USER", "")
        smtp_password = os.getenv("SMTP_PASSWORD", "")
        
        if not smtp_user or not smtp_password:
            raise HTTPException(status_code=500, detail="Email configuration not set. Please configure SMTP settings.")
        
        msg = MIMEMultipart()
        msg['From'] = smtp_user
        msg['To'] = recipient_email
        msg['Subject'] = "Your AI-Generated Content"
        
        body = f"""
        <html>
        <body>
            <h2>Your AI-Generated Caption</h2>
            <p><strong>Original Text:</strong> {original_text}</p>
            <p><strong>AI Caption:</strong> {caption}</p>
        </body>
        </html>
        """
        msg.attach(MIMEText(body, 'html'))
        
        if thumbnail_bytes:
            img_part = MIMEImage(thumbnail_bytes)
            img_part.add_header('Content-Disposition', 'attachment', filename='thumbnail.jpg')
            msg.attach(img_part)
        
        await aiosmtplib.send(
            msg,
            hostname=smtp_host,
            port=smtp_port,
            username=smtp_user,
            password=smtp_password,
            start_tls=True
        )
        return True
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to send email: {str(e)}")

@app.get("/healthz")
async def healthz():
    return {"status": "ok"}

@app.post("/process")
async def process_content(
    text: str = Form(...),
    email: str = Form(...),
    image: UploadFile = File(None)
):
    try:
        thumbnail_bytes = None
        thumbnail_base64 = None
        
        if image:
            image_bytes = await image.read()
            thumbnail_bytes = create_thumbnail(image_bytes)
            thumbnail_base64 = base64.b64encode(thumbnail_bytes).decode('utf-8')
        
        caption = await generate_caption(text, image is not None)
        
        await send_email(email, caption, thumbnail_bytes, text)
        
        return JSONResponse({
            "success": True,
            "caption": caption,
            "thumbnail": thumbnail_base64,
            "message": "Content processed and email sent successfully!"
        })
    except HTTPException as he:
        raise he
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
