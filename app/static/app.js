// Two small jobs that need the browser. Everything else works without this file.
(function () {
  // today's date in the reader's own time zone (the server's clock is in UTC)
  var date = document.getElementById("today");
  if (date) {
    date.textContent = new Date().toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" });
  }
  // a picture chosen from the device, or a screenshot pasted on a computer
  var LONGEST_SIDE = 1600;
  // phone photos are far bigger than a recipe card needs, and every backup carries them
  async function smaller(file) {
    try {
      var picture = await createImageBitmap(file);
      var scale = Math.min(1, LONGEST_SIDE / Math.max(picture.width, picture.height));
      var canvas = document.createElement("canvas");
      canvas.width = Math.round(picture.width * scale);
      canvas.height = Math.round(picture.height * scale);
      var paint = canvas.getContext("2d");
      paint.fillStyle = "#fff";  // JPEG has no see-through parts
      paint.fillRect(0, 0, canvas.width, canvas.height);
      paint.drawImage(picture, 0, 0, canvas.width, canvas.height);
      var jpeg = await new Promise(function (done) { canvas.toBlob(done, "image/jpeg", 0.85); });
      return jpeg && jpeg.size < file.size ? jpeg : file;
    } catch (e) {
      return file;  // the server checks it either way
    }
  }
  async function sendPhoto(file) {
    var block = document.getElementById("photo-block");
    var saveButtons = block.closest("form").querySelectorAll('button[type="submit"]');
    var current = block.querySelector('input[name="photo_token"]');
    var body = new FormData();
    saveButtons.forEach(function (b) { b.disabled = true; });  // Save would miss the picture
    problem(false);
    try {
      body.append("photo", await smaller(file), "photo");
      body.append("photo_token", current ? current.value : "");
      var reply = await fetch("/r/new/photo/upload", { method: "POST", body: body });
      if (!reply.ok) throw new Error(reply.status);
      block.outerHTML = await reply.text();
      htmx.process(document.getElementById("photo-block"));
    } catch (e) {
      problem(true);
    }
    saveButtons.forEach(function (b) { b.disabled = false; });
  }
  document.addEventListener("change", function (event) {
    if (event.target.id === "photo-file" && event.target.files.length) sendPhoto(event.target.files[0]);
  });
  document.addEventListener("paste", function (event) {
    var image = Array.from(event.clipboardData.files).find(function (f) { return f.type.startsWith("image/"); });
    if (image && document.getElementById("photo-block")) {
      event.preventDefault();
      sendPhoto(image);
    }
  });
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
