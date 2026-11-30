"use strict";
(() => {
  const price = "#b6a2ff";
  const signal = "#67d8c9";
  const muted = "#a3adc8";
  const grid = "#293245";
  const dateFormat = new Intl.DateTimeFormat("en-US", {month: "short", day: "numeric", timeZone: "UTC"});
  const date = day => dateFormat.format(new Date(day + "T12:00Z"));
  const number = (value, digits = 2) => Number(value).toFixed(digits);

  class DeskChart {
    constructor(canvas, output) {
      this.canvas = canvas;
      this.output = output;
      this.rows = [];
      this.kind = "price";
      this.hover = null;
      this.box = null;
      const repaint = () => this.draw();
      new ResizeObserver(repaint).observe(canvas);
      canvas.addEventListener("pointermove", event => this.inspectPointer(event));
      canvas.addEventListener("pointerdown", event => this.inspectPointer(event));
      canvas.addEventListener("pointerleave", event => {
        if (event.pointerType === "mouse") this.inspect(null);
      });
      canvas.addEventListener("blur", () => this.inspect(null));
      canvas.addEventListener("keydown", event => {
        if (!["ArrowLeft", "ArrowRight", "Home", "End", "Escape"].includes(event.key)) return;
        event.preventDefault();
        if (event.key === "Escape") return this.inspect(null);
        const last = this.rows.length - 1;
        const move = event.key === "ArrowLeft" ? -1 : 1;
        const index = event.key === "Home" ? 0 : event.key === "End" ? last : (this.hover ?? last) + move;
        this.inspect(Math.max(0, Math.min(last, index)));
      });
    }

    render(rows, kind) {
      this.rows = rows;
      this.kind = kind;
      this.hover = null;
      this.output.textContent = "";
      this.draw();
    }

    describe(row) {
      if (this.kind === "price") {
        return [date(row.day), "Close  $" + number(row.close), "Volume  " + row.volume.toLocaleString("en-US")];
      }
      if (!Number.isFinite(row[this.kind])) return [date(row.day), "Indicator warming up"];
      if (this.kind === "rsi") return [date(row.day), "RSI  " + number(row.rsi)];
      return [date(row.day), "MACD  " + number(row.macd, 4),
        "Signal  " + number(row.signal, 4), "Histogram  " + number(row.histogram, 4)];
    }

    inspect(index) {
      if (index === this.hover || !this.rows.length) return;
      this.hover = index;
      this.output.textContent = index === null ? "" : this.describe(this.rows[index]).join(", ");
      this.draw();
    }

    inspectPointer(event) {
      if (!this.box || !this.rows.length) return;
      const point = event.clientX - this.canvas.getBoundingClientRect().left;
      const fraction = (point - this.box.left) / this.box.wide;
      this.inspect(Math.max(0, Math.min(this.rows.length - 1, Math.round(fraction * (this.rows.length - 1)))));
    }

    draw() {
      const {canvas, rows, kind} = this;
      const width = canvas.clientWidth;
      const height = canvas.clientHeight;
      if (width < 160 || height < 120 || !rows.length) return;
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      canvas.width = Math.round(width * dpr);
      canvas.height = Math.round(height * dpr);
      const ctx = canvas.getContext("2d");
      ctx.scale(dpr, dpr);
      const left = 9, right = width - 67, top = 12, bottom = height - 37;
      const wide = right - left, tall = bottom - top;
      const x = index => left + wide * index / Math.max(1, rows.length - 1);
      this.box = {left, wide};
      let low, high, ticks;
      if (kind === "rsi") {
        low = 0;
        high = 100;
        ticks = [0, 30, 50, 70, 100];
      } else if (kind === "macd") {
        high = Math.max(.01, ...rows.flatMap(row => [row.macd, row.signal, row.histogram])
          .filter(Number.isFinite).map(Math.abs)) * 1.15;
        low = -high;
        ticks = [low, low / 2, 0, high / 2, high];
      } else {
        const values = rows.map(row => row.close);
        low = Math.min(...values);
        high = Math.max(...values);
        const pad = Math.max((high - low) * .16, high * .004);
        low -= pad;
        high += pad;
        ticks = Array.from({length: 5}, (_, i) => low + (high - low) * i / 4);
      }
      const y = value => bottom - tall * (value - low) / (high - low);

      ctx.font = "12px system-ui";
      ctx.lineWidth = 1;
      for (const tick of ticks) {
        const level = y(tick);
        ctx.strokeStyle = grid;
        ctx.setLineDash(kind === "rsi" && [30, 70].includes(tick) ? [4, 4] : []);
        ctx.beginPath();
        ctx.moveTo(left, level);
        ctx.lineTo(right, level);
        ctx.stroke();
        ctx.fillStyle = muted;
        ctx.fillText(kind === "price" ? "$" + number(tick) : number(tick, kind === "rsi" ? 0 : 3), right + 8, level + 4);
      }

      ctx.setLineDash([]);
      const labels = Math.min(width < 390 ? 3 : 5, rows.length);
      for (let i = 0; i < labels; i++) {
        const index = Math.round(i * (rows.length - 1) / Math.max(1, labels - 1));
        const caption = date(rows[index].day);
        const labelLeft = Math.min(right - ctx.measureText(caption).width, Math.max(left, x(index) - ctx.measureText(caption).width / 2));
        ctx.fillText(caption, labelLeft, height - 14);
      }

      const barWidth = Math.max(1, Math.min(11, wide / rows.length * .63));
      const drawBars = (field, base, barHeight, color) => {
        rows.forEach((row, index) => {
          if (!Number.isFinite(row[field])) return;
          const h = barHeight(row[field]);
          ctx.fillStyle = color(row[field]);
          ctx.fillRect(x(index) - barWidth / 2, Math.min(base, base - h), barWidth, Math.abs(h));
        });
      };

      ctx.save();
      ctx.beginPath();
      ctx.rect(left - 1, top - 2, wide + 2, tall + 4);
      ctx.clip();
      if (kind === "price") {
        const maxVolume = Math.max(1, ...rows.map(row => row.volume));
        drawBars("volume", bottom, value => tall * .21 * value / maxVolume, () => "#6e629350");
        const shade = ctx.createLinearGradient(0, top, 0, bottom);
        shade.addColorStop(0, "#a58aff53");
        shade.addColorStop(1, "#a58aff03");
        ctx.fillStyle = shade;
        ctx.beginPath();
        ctx.moveTo(left, bottom);
        rows.forEach((row, index) => ctx.lineTo(x(index), y(row.close)));
        ctx.lineTo(right, bottom);
        ctx.closePath();
        ctx.fill();
      } else if (kind === "macd") {
        drawBars("histogram", y(0), value => y(0) - y(value),
          value => value >= 0 ? "#5bd7ab70" : "#ff8f9c70");
      }

      const drawLine = (field, color) => {
        let previous = false;
        ctx.beginPath();
        rows.forEach((row, index) => {
          const value = row[field];
          if (!Number.isFinite(value)) {
            previous = false;
            return;
          }
          if (previous) ctx.lineTo(x(index), y(value));
          else ctx.moveTo(x(index), y(value));
          previous = true;
        });
        ctx.strokeStyle = color;
        ctx.lineWidth = 2.2;
        ctx.lineJoin = "round";
        ctx.stroke();
      };
      drawLine(kind === "price" ? "close" : kind, price);
      if (kind === "macd") drawLine("signal", signal);
      ctx.restore();

      if (this.hover !== null) {
        const row = rows[this.hover];
        const anchor = x(this.hover);
        ctx.beginPath();
        ctx.strokeStyle = "#b3a1e599";
        ctx.lineWidth = 1;
        ctx.setLineDash([3, 3]);
        ctx.moveTo(anchor, top);
        ctx.lineTo(anchor, bottom);
        ctx.stroke();
        ctx.setLineDash([]);
        const level = row[kind === "price" ? "close" : kind];
        if (Number.isFinite(level)) {
          ctx.beginPath();
          ctx.arc(anchor, y(level), 3.8, 0, 2 * Math.PI);
          ctx.fillStyle = price;
          ctx.fill();
        }
        const lines = this.describe(row);
        const boxWidth = Math.max(...lines.map(line => ctx.measureText(line).width)) + 22;
        const boxHeight = lines.length * 17 + 13;
        const boxLeft = anchor + boxWidth + 14 < width ? anchor + 10 : Math.max(3, anchor - boxWidth - 10);
        ctx.fillStyle = "#20283c";
        ctx.strokeStyle = "#534866";
        ctx.beginPath();
        ctx.roundRect(boxLeft, top + 4, boxWidth, boxHeight, 6);
        ctx.fill();
        ctx.stroke();
        ctx.fillStyle = "#f0eaff";
        lines.forEach((line, index) => ctx.fillText(line, boxLeft + 11, top + 22 + index * 17));
      }
    }
  }

  globalThis.DeskChart = DeskChart;
})();
