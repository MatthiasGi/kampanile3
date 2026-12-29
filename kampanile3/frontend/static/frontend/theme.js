// Hell oder dunkel folgt dem Gerät. Ohne defer im <head> laden, sonst blitzt die Seite hell auf.
{
  const dunkel = matchMedia("(prefers-color-scheme: dark)");
  const setzen = () => (document.documentElement.dataset.bsTheme = dunkel.matches ? "dark" : "light");
  dunkel.addEventListener("change", setzen);
  setzen();
}
