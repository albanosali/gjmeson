# gjmeson

The lessons for **Gjyshja Mëson**, an Android app that teaches Grandma English from Albanian.
The app looks here each time it is opened and downloads whatever is new. No app update is needed.

## Add words
1. Open [`lessons.txt`](lessons.txt) and press the pencil.
2. Add a line under a topic, or a whole new topic:

   ```
   = kitchen | 🍳 | Në kuzhinë
   🥄 | Spoon | Lugë | spuun
   🍴 | Fork | Pirun | fork
   🔪 | Knife | Thikë | najf
   ```

   That is: picture | English | Albanian | how to say it, in Albanian spelling.
   A topic line is: `=` id | picture | Albanian title. The id is one short new word, a-z only.
3. Press **Commit changes**. Within some minutes GitHub makes the recordings and publishes them.
   The **Actions** tab shows a green tick, or a red cross with the line to correct. A mistake is
   never published: phones keep the last good lessons.

To use your own picture, put `name.png` in `pictures/` and write `name` instead of an emoji.

## What is here
- `lessons.txt` words, `phrases.txt` spoken app messages, `pictures/` your own pictures
- `published/` what the app downloads. Made by a program, do not edit by hand
- `tools/publish.py` makes `published/`

Everything here is public, so do not add private names, photos or phone numbers.

`tools/coverage.py` shows how much of spoken English the lessons contain, and which common words are
still missing (word counts: SUBTLEX-US).

## Credits
- Pictures: Microsoft Fluent Emoji (MIT), via `@lobehub/fluent-emoji-3d`
- English voice: Piper `en_US-kristin-medium` (public domain recordings)
- Albanian voice: Piper `sq_AL-edon-medium` (CC0 recordings)
