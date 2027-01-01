"use strict";
const { test } = require("node:test");
const assert = require("node:assert");
const S = require("../board/studio.js");

test("days read like a person says them", () => {
  assert.equal(S.dayName("2027-01-01", "2027-01-01"), "Today");
  assert.equal(S.dayName("2027-01-02", "2027-01-01"), "Tomorrow");
  assert.equal(S.dayName("2026-12-31", "2027-01-01"), "Yesterday");
  assert.equal(S.dayName("2027-01-04", "2027-01-01"), "Mon 4 Jan");
  assert.equal(S.dayName("2025-06-02", "2027-01-01"), "Mon 2 Jun 2025");
  assert.equal(S.monday("2027-01-03"), "2026-12-28");
  assert.equal(S.addDays("2026-12-31", 1), "2027-01-01");
  assert.equal(S.addDays("2027-03-28", 1), "2027-03-29");   // the night the clocks change
});

test("figures stay short", () => {
  assert.deepEqual([999, 1000, 1540, 15400, 1e6, null].map(S.short), ["999", "1K", "1.5K", "15K", "1M", ""]);
  assert.equal(S.duration(109), "1 h 49");
  assert.equal(S.duration(8), "8 min");
  assert.equal(S.plural(1, "post"), "1 post");
});

test("addresses come back as they were written, earlier ones open in the earlier page", () => {
  for (const s of [{view: "today", id: "", p: null}, {view: "series", id: "night-tips", p: null}, {view: "pieces", id: "", p: "lantern"}, {view: "tool", id: "script/a-b?x=1", p: null}])
    assert.deepEqual(S.readAddress(S.writeAddress(s)), s);
  assert.deepEqual(S.readAddress("#/calendar?platform=tiktok"), {view: "tool", id: "calendar?platform=tiktok", p: null});
  assert.deepEqual(S.readAddress("#/content/lantern:x"), {view: "tool", id: "content/lantern:x", p: null});
  assert.equal(S.readAddress("#/nothing").view, "today");
  assert.equal(S.readAddress("").view, "today");
});

test("one card a day for a piece, whatever its accounts, and nothing that was removed", () => {
  const post = (platform, date, time, state) => ({platform, date, time, state, account: platform});
  const a = {stage: "planned", posts: [post("tiktok", "2027-01-02", "19:00", "planned"), post("youtube", "2027-01-02", "18:00", "published"), post("x", "2027-01-02", "08:00", "removed")]};
  const b = {stage: "planned", posts: [post("x", "2027-01-02", "08:00", "planned")]};
  const day = S.onDay([a, b, {stage: "aside", posts: a.posts}], "2027-01-02");
  assert.deepEqual(day.map(x => [x.c === b, x.time, x.platforms, x.state]), [[true, "08:00", ["x"], "planned"], [false, "18:00", ["tiktok", "youtube"], "planned"]]);
});

test("the share of the best posts needs enough posts", () => {
  const piece = (v, i) => ({title: "t" + i, posts: [{views: v, state: "published", date: `2026-12-${String(i + 1).padStart(2, "0")}`, account: "a"}]});
  assert.equal(S.hits([1, 2, 3].map(piece)), null);
  const h = S.hits([10, 10, 10, 10, 10, 10, 10, 10, 10, 1000, 500, 400].map(piece));
  assert.deepEqual([h.share, h.usual, h.best.map(p => p.v)], [95, 10, [1000, 500, 400]]);
});

test("the night books one job after the other", () => {
  const at = (h, m) => new Date(2027, 0, 2, h, m).getTime() / 1000, now = new Date(2027, 0, 1, 12).getTime();
  const n = S.night([{next: at(2, 5), minutes: 10}, {next: at(2, 0), minutes: 120}, {next: at(9, 0), minutes: 5}, {next: at(2, 0), minutes: 30, paused: true}], "02:00-08:00", now);
  assert.equal(n.jobs.length, 2);
  assert.equal(n.jobs[0].left, 0);
  assert.equal(Math.round(n.jobs[1].left), 33);   // starts when the first one ends
  assert.equal(n.booked, 130);
});

test("text of others never becomes markup", () => assert.equal(S.esc(`<b a="1">'&`), "&lt;b a=&quot;1&quot;&gt;&#39;&amp;"));
