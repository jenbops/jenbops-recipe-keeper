// Two small jobs that need the browser. Everything else works without this file.
(function () {
  // today's date in the reader's own time zone (the server's clock is in UTC)
  var date = document.getElementById("today");
  if (date) {
    date.textContent = new Date().toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" });
  }
  // "Made Dec 14" in the reader's own time zone, also after a button swaps in new HTML
  function localDates() {
    document.querySelectorAll(".marks time").forEach(function (t) {
      t.textContent = new Date(t.dateTime).toLocaleDateString(undefined, { month: "short", day: "numeric" });
    });
  }
  localDates();
  document.addEventListener("htmx:afterSettle", localDates);
  // "All recipes" clears the tag chips and keeps what is typed in the search box
  var all = document.getElementById("all-chip");
  if (all) {
    all.addEventListener("click", function (event) {
      event.preventDefault();
      var checked = document.querySelectorAll('input[name="tag"]:checked');
      checked.forEach(function (box) { box.checked = false; });
      if (checked.length) checked[0].dispatchEvent(new Event("change", { bubbles: true }));
    });
  }
  // say so when a button's request fails (nothing on the page changes until the server confirms)
  function problem(show) {
    var box = document.getElementById("problem");
    box.textContent = show ? "That did not save. Check your connection and try again." : "";
    box.hidden = !show;
  }
  ["htmx:responseError", "htmx:sendError"].forEach(function (name) {
    document.addEventListener(name, function () { problem(true); });
  });
  document.addEventListener("htmx:beforeRequest", function () { problem(false); });
})();
