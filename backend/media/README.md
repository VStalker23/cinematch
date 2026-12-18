# Media directory

Videos, subtitles and posters placed here are served by the backend and are
**not tracked by Git** (see the root `.gitignore`).

Only add files you own, are licensed to use, or that are verified public domain.
Create movies and upload authorized media through the admin page. You can also set
`video_ref`/`subtitle_ref` manually in the admin page; the value
must be a relative path inside this directory (`.mp4`, `.vtt`, `.svg/.png/.jpg/.webp`).

The backend does not accept absolute paths, `..`, backslashes or symlinks that escape this directory.
Keep existing `demo` files and references: they may contain independently added media.
