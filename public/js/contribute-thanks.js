// /contribute/thanks: the OpenBooks ledger isn't live yet, so its button
// shows a notice instead of navigating. Remove once /openbooks is real.
document.addEventListener("DOMContentLoaded", () => {
  const link = document.querySelector("[data-openbooks-notice]");
  if (!link) return;
  link.addEventListener("click", (event) => {
    event.preventDefault();
    window.alert(link.dataset.notice);
  });
});
