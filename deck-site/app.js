(function () {
  var total = 10;
  var index = 0;
  var img = document.getElementById("slide");
  var cur = document.getElementById("cur");
  var frame = document.querySelector(".frame");

  for (var i = 2; i <= total; i++) {
    var pre = new Image();
    pre.src = "slides/slide-" + String(i).padStart(2, "0") + ".png";
  }

  function show(next) {
    next = Math.max(0, Math.min(total - 1, next));
    if (next === index) return;
    index = next;
    var src = "slides/slide-" + String(index + 1).padStart(2, "0") + ".png";
    img.classList.add("swapping");
    var loader = new Image();
    loader.onload = function () {
      img.src = src;
      img.alt = "Slide " + (index + 1) + " of " + total;
      img.classList.remove("swapping");
    };
    loader.src = src;
    cur.textContent = String(index + 1).padStart(2, "0");
  }

  document.getElementById("prev").addEventListener("click", function () { show(index - 1); });
  document.getElementById("next").addEventListener("click", function () { show(index + 1); });

  document.addEventListener("keydown", function (e) {
    if (e.key === "ArrowRight" || e.key === " " || e.key === "PageDown") { e.preventDefault(); show(index + 1); }
    if (e.key === "ArrowLeft" || e.key === "PageUp") { e.preventDefault(); show(index - 1); }
    if (e.key === "Home") { e.preventDefault(); show(0); }
    if (e.key === "End") { e.preventDefault(); show(total - 1); }
  });

  frame.addEventListener("click", function (e) {
    var rect = img.getBoundingClientRect();
    if (e.clientX < rect.left || e.clientX > rect.right) return;
    show(index + (e.clientX < rect.left + rect.width / 2 ? -1 : 1));
  });

  var startX = null;
  document.addEventListener("touchstart", function (e) { startX = e.touches[0].clientX; }, { passive: true });
  document.addEventListener("touchend", function (e) {
    if (startX === null) return;
    var dx = e.changedTouches[0].clientX - startX;
    if (Math.abs(dx) > 40) show(index + (dx < 0 ? 1 : -1));
    startX = null;
  }, { passive: true });
})();
