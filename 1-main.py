import os
import io
import re
from PIL import Image
from music_tag import load_file
from pyrogram import Client, filters
from pyrogram.types import InlineKeyboardMarkup, InlineKeyboardButton


BOT_TOKEN = os.environ.get("BOT_TOKEN")
API_ID = os.environ.get("API_ID")
API_HASH = os.environ.get("API_HASH")
CAPTION = os.environ.get("DYNAMIC_CAPTION")
if 'CUSTOM_TAG' in os.environ:
    custom_tag = " [" + os.environ.get("CUSTOM_TAG") + "]"
else:
    custom_tag = " "

Bot = Client(
    "Bot",
    bot_token = BOT_TOKEN,
    api_id = API_ID,
    api_hash = API_HASH
)


MIME_EXTENSIONS = {
    "audio/mpeg": ".mp3",
    "audio/mp3": ".mp3",
    "audio/flac": ".flac",
    "audio/x-flac": ".flac",
    "audio/mp4": ".m4a",
    "audio/x-m4a": ".m4a",
    "audio/ogg": ".ogg",
    "audio/opus": ".opus",
    "audio/x-wav": ".wav",
    "audio/wav": ".wav",
}

AUDIO_EXTENSIONS = (
    ".mp3", ".m4a", ".m4b", ".mp4", ".aac", ".flac", ".ogg", ".oga", ".opus",
    ".wav", ".wma", ".aiff", ".aif", ".ape", ".wv", ".dsf", ".mka",
)

# new cover art waiting for the next audio, by chat id
new_covers = {}

START_TXT = """
Hi {}, I am Auto Music Tagger Bot.
I will remove all usernames in the music tags automatically, and append your own username to music if you defined it already.

Send a music to get started.
To change the cover art, send a photo first, then send the music.
"""

START_BTN = InlineKeyboardMarkup(
        [[
        InlineKeyboardButton('Source Code', url='https://github.com/samadii/AutoMusicTagEditor'),
        ]]
    )


@Bot.on_message(filters.command(["start"]))
async def start(bot, update):
    text = START_TXT.format(update.from_user.mention)
    reply_markup = START_BTN
    await update.reply_text(
        text=text,
        disable_web_page_preview=True,
        reply_markup=reply_markup
    )

   
@Bot.on_message(filters.private & filters.photo)
async def set_cover(bot, m):
    os.makedirs("temp", exist_ok=True)
    cover_path = f"temp/cover_{m.chat.id}.jpg"
    await m.download(cover_path)
    new_covers[m.chat.id] = cover_path
    await m.reply_text("Cover saved. Now send the music and I will use this photo as its cover art.")


@Bot.on_message(filters.private & (filters.audio | filters.document))
async def autotag(bot, m):
    # audio can also arrive as a document (flac, wma, ogg and others often do)
    media = m.audio or m.document
    if m.audio is None and not is_audio_document(media):
        return
    fname = media.file_name or "audio"
    ext = get_extension(fname, media.mime_type)
    if not os.path.splitext(fname)[1]:
        fname += ext
    path = f"temp/{m.chat.id}_{m.id}{ext}"
    art_path = f"temp/{m.chat.id}_{m.id}.jpg"
    await m.download(path)
    try:
        music = load_file(path)
    except Exception as e:
        # the library cannot read this format, send it back as it is
        print(e)
        music = None

    if music is None:
        try:
            await bot.send_audio(
                chat_id=m.chat.id,
                file_name=get_cleaned_tags(fname),
                caption="This format does not support tag editing, so I sent it back unchanged.",
                audio=path
            )
        except Exception as e:
            print(e)
        finally:
            if os.path.exists(path):
                os.remove(path)
        return

    try:
        artwork = music['artwork']
        image_data = artwork.value.data
        img = Image.open(io.BytesIO(image_data))
        img.convert("RGB").save(art_path)
    except Exception:
        artwork = None
  
    cover_path = new_covers.pop(m.chat.id, None)
    if cover_path and os.path.exists(cover_path):
        os.replace(cover_path, art_path)
        with open(art_path, "rb") as f:
            music['artwork'] = f.read()
        artwork = True

    fname = get_cleaned_tags(fname)
    title = get_cleaned_tags(f"{music['title']}")
    artist = get_cleaned_tags(f"{music['artist']}")
    album = get_cleaned_tags(f"{music['album']}")
    genre = get_cleaned_tags(f"{music['genre']}")
    comment = get_cleaned_tags(f"{music['comment']}")
    lyrics = get_cleaned_tags(f"{music['lyrics']}")
    t, a, al, g = title, artist, album, genre
    
    # remove old tags
    music.remove_tag('comment')
    music.remove_tag('artist')
    music.remove_tag('lyrics')
    music.remove_tag('title')
    music.remove_tag('album')
    music.remove_tag('genre')
    
    # apply new tags
    music['artist'] = artist + custom_tag
    music['title'] = title + custom_tag
    music['album'] = album + custom_tag
    music['genre'] = genre + custom_tag
    music['comment'] = comment + custom_tag
    music['lyrics'] = lyrics + custom_tag
    try:
        music.save()
    except Exception as e:
        # some formats (raw aac for example) cannot store tags
        print(e)

    if CAPTION == "TRUE":
        caption = "✏️ Title: " + t + "\n" + "👤 Artist: " + a + "\n" + "💽 Album: " + al + "\n" + "🎼 Genre: " + g
    else:
        caption = m.caption if m.caption else " "

    try:
        await bot.send_audio(
            chat_id=m.chat.id,
            file_name=fname,
            performer=a,
            title=t,
            duration=m.audio.duration if m.audio else 0,
            caption=caption,
            thumb=art_path if artwork is not None else None,
            audio=path
        )
    except Exception as e:
        print(e)
    finally:
        for p in (path, art_path):
            if os.path.exists(p):
                os.remove(p)

def is_audio_document(doc):
    if doc is None:
        return False
    ext = os.path.splitext(doc.file_name or "")[1].lower()
    return (doc.mime_type or "").lower().startswith("audio/") or ext in AUDIO_EXTENSIONS


def get_extension(file_name, mime_type):
    # keep the original extension so flac, m4a, ogg etc. are not saved as mp3
    ext = os.path.splitext(file_name or "")[1].lower()
    if ext and re.fullmatch(r"\.[a-z0-9]{1,5}", ext):
        return ext
    return MIME_EXTENSIONS.get((mime_type or "").lower(), ".mp3")


def get_cleaned_tags(tag):
    if tag.__contains__("@") or tag.__contains__(".me/"):
        tag = re.sub(r'\S*[tT]\.me\S*|\S*@\S*', '', tag).replace('  ', ' ')
    if tag.startswith(' '):
        tag = tag.split(' ', 1)[+1]
    return tag

Bot.run()
