// Keep bookmarks from the original hash-based workshop and its session data.
if (/^#skill\/hunchrun(?:\/|$)/.test(location.hash)) {
  location.replace('practice/index.html' + location.hash);
} else if (/^#(?:skill\/|catalog$|ideas$|library$|home$)/.test(location.hash)) {
  location.replace('cabinet.html' + location.hash);
}
