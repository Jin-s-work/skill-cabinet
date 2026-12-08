// Keep bookmarks from the original hash-based workshop and its session data.
if (/^#skill\/(?:hunchrun|ganum)(?:\/|$)/.test(location.hash)) {
  location.replace('practice/index.html' + location.hash.replace('#skill/hunchrun', '#skill/ganum'));
} else if (/^#(?:skill\/|catalog$|ideas$|library$|home$)/.test(location.hash)) {
  location.replace('cabinet.html' + location.hash);
}
