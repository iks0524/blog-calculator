"""건강보험 계산기 연간↔월간 단위 전환 시 원본 연간 금액 보존 회귀 테스트.

QuickJS로 common.js·health.js를 실행하고 index.html의 단위 토글 DOM을 흉내 내
단위 버튼 클릭(click 핸들러)·입력창 직접 편집(input 핸들러)·readAnnual·렌더 결과를 검증합니다.

실행:
  python3 -m unittest discover -s tests -v
"""
import json
import os
import re
import unittest
from html.parser import HTMLParser

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

try:
    import quickjs  # type: ignore
except Exception:  # pragma: no cover
    quickjs = None


class _DefaultsParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.values = {}
        self.checked = {}

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "input" and "id" in a:
            self.values[a["id"]] = a.get("value", "") if a.get("type") != "checkbox" else ""
            self.checked[a["id"]] = "checked" in a


STUB_JS = r"""
var __values = __VALUES__; var __checked = __CHECKED__;
var window = {}; window.BlogCalc = {};
var console = { log: function(){}, error: function(){} };
function ClassList(classes){
  this._ = {};
  for (var i = 0; i < classes.length; i++) this._[classes[i]] = true;
}
ClassList.prototype.add = function(c){ this._[c] = true; };
ClassList.prototype.remove = function(c){ delete this._[c]; };
ClassList.prototype.toggle = function(c, on){
  if (on === undefined) on = !this._[c];
  if (on) this._[c] = true; else delete this._[c];
};
ClassList.prototype.contains = function(c){ return !!this._[c]; };
function El(id){
  this.id = id;
  this.value = (__values[id] !== undefined ? __values[id] : '');
  this.checked = !!__checked[id];
  this.hidden = false; this.textContent = ''; this.innerHTML = '';
  this.options = []; this.tabIndex = 0;
  this.classList = new ClassList([]);
  this._attrs = {}; this._listeners = {};
}
El.prototype.addEventListener = function(type, fn){
  (this._listeners[type] = this._listeners[type] || []).push(fn);
};
El.prototype.dispatchEvent = function(ev){
  var l = this._listeners[ev.type] || [];
  for (var i = 0; i < l.length; i++) l[i].call(this, ev);
  return true;
};
El.prototype.setAttribute = function(k, v){ this._attrs[k] = v; };
El.prototype.getAttribute = function(k){ return this._attrs[k] || null; };
El.prototype.querySelectorAll = function(){ return []; };
El.prototype.querySelector = function(){ return null; };
function Event(type, opts){ this.type = type; this.bubbles = !!(opts && opts.bubbles); }
function UnitBtn(unit, active){
  this._unit = unit;
  this.classList = new ClassList(active ? ['unit-btn', 'active'] : ['unit-btn']);
  this.parentElement = null;
}
UnitBtn.prototype.getAttribute = function(k){ return k === 'data-unit' ? this._unit : null; };
UnitBtn.prototype.closest = function(sel){ return sel === '.unit-btn' ? this : null; };
function UnitBox(id){
  this._id = id;
  this.buttons = [new UnitBtn('annual', true), new UnitBtn('monthly', false)];
  for (var i = 0; i < this.buttons.length; i++) this.buttons[i].parentElement = this;
}
UnitBox.prototype.getAttribute = function(k){ return k === 'data-unit-for' ? this._id : null; };
UnitBox.prototype.querySelectorAll = function(sel){ return sel === '.unit-btn' ? this.buttons : []; };
UnitBox.prototype.querySelector = function(sel){
  if (sel === '.unit-btn.active'){
    for (var i = 0; i < this.buttons.length; i++) if (this.buttons[i].classList.contains('active')) return this.buttons[i];
    return null;
  }
  if (sel === '.unit-btn') return this.buttons[0];
  return null;
};
var __els = {}; var __boxes = {}; var __docListeners = {};
var __unitIds = __UNIT_IDS__;
for (var __i = 0; __i < __unitIds.length; __i++) __boxes[__unitIds[__i]] = new UnitBox(__unitIds[__i]);
var document = {
  readyState: 'loading',
  addEventListener: function(type, fn){ (__docListeners[type] = __docListeners[type] || []).push(fn); },
  getElementById: function(id){ if (!__els[id]) __els[id] = new El(id); return __els[id]; },
  querySelector: function(sel){
    var m = /^\[data-unit-for="(.+)"\]$/.exec(sel);
    if (m) return __boxes[m[1]] || null;
    return null;
  },
  querySelectorAll: function(sel){
    if (sel === '[data-unit-for]'){
      var a = [];
      for (var k in __boxes) a.push(__boxes[k]);
      return a;
    }
    return [];
  }
};
var history = { replaceState: function(){} };
var URLSearchParams = function(){ this.get = function(){ return null; }; this.has = function(){ return false; }; };
function __clickUnit(id, unit){
  var box = __boxes[id];
  var btn = unit === 'annual' ? box.buttons[0] : box.buttons[1];
  var ev = { target: btn, preventDefault: function(){} };
  var l = __docListeners['click'] || [];
  for (var i = 0; i < l.length; i++) l[i](ev);
}
function __userEdit(id, value){
  var el = document.getElementById(id);
  el.value = value;
  el.dispatchEvent(new Event('input', {bubbles: true}));
}
"""


@unittest.skipUnless(quickjs is not None, "quickjs 미설치 — 단위 전환 테스트 건너뜀")
class TestHealthUnitRoundTrip(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        p = _DefaultsParser()
        with open(os.path.join(ROOT, "index.html"), encoding="utf-8") as f:
            html = f.read()
        p.feed(html)
        unit_ids = sorted(set(re.findall(r'data-unit-for="([^"]+)"', html)))
        cls.ctx = quickjs.Context()
        cls.ctx.eval(
            STUB_JS.replace("__VALUES__", json.dumps(p.values, ensure_ascii=False))
                   .replace("__CHECKED__", json.dumps(p.checked))
                   .replace("__UNIT_IDS__", json.dumps(unit_ids))
        )
        for name in ["common.js", "health.js"]:
            with open(os.path.join(ROOT, name), encoding="utf-8") as f:
                cls.ctx.eval(f.read())
        for y in (2026,):
            with open(os.path.join(ROOT, f"rates-{y}.json"), encoding="utf-8") as f:
                cls.ctx.eval(f"window.App.rates[{y}] = " + f.read() + ";")
        cls.ctx.eval("window.App.initUnitToggles();")

    def setUp(self):
        # 이전 테스트가 남긴 단위·캐시를 초기화한 뒤
        self.ctx.eval("""
          ['h-fin','h-public','h-earned','h-business','h-other'].forEach(function(id){
            var el = document.getElementById(id);
            el.value = '0';
            el.dispatchEvent(new Event('input', {bubbles: true}));
            __clickUnit(id, 'annual');
          });
        """)
        # 기준 사례: 2026년, 직계존속(부모), 공적연금 연 18,000,000원, 금융소득 연 10,000,001원, 나머지 0원
        self.ctx.eval("""
          document.getElementById('h-fin').value = '10,000,001';
          document.getElementById('h-fin').dispatchEvent(new Event('input', {bubbles: true}));
          document.getElementById('h-public').value = '18,000,000';
          document.getElementById('h-public').dispatchEvent(new Event('input', {bubbles: true}));
          document.getElementById('h-earned').value = '0';
          document.getElementById('h-business').value = '0';
          document.getElementById('h-other').value = '0';
          document.getElementById('h-property').value = '0';
          document.getElementById('h-relation').value = 'parent';
          document.getElementById('h-include-fun').checked = false;
          document.getElementById('h-registered').checked = false;
          document.getElementById('h-rental').checked = false;
          document.getElementById('h-disabled').checked = false;
          document.getElementById('h-veteran').checked = false;
        """)

    def ev(self, expr):
        return json.loads(self.ctx.eval("JSON.stringify(" + expr + ")"))

    def fmt(self, n):
        # QuickJS의 toLocaleString은 구분 쉼표를 붙이지 않으므로 계산기 포맷터로 기대 표시값을 만든다
        return self.ctx.eval(f"window.App.fmt.num({int(n)})")
    def render_result(self):
        self.ctx.eval("window.App.modules['health'].render();")
        return self.ctx.eval("document.getElementById('h-result').innerHTML")

    def test_round_trip_preserves_annual_amount_and_result(self):
        self.assertEqual(self.ctx.eval("document.getElementById('h-fin').value"), "10,000,001")
        self.assertIn("탈락 · 지역가입자 전환 예상", self.render_result())

        # 단위만 월간으로 전환 (숫자 입력창 편집 없음)
        self.ctx.eval("__clickUnit('h-fin', 'monthly');")
        self.assertEqual(self.ev("window.App.unitOf('h-fin')"), "monthly")
        self.assertEqual(self.ctx.eval("document.getElementById('h-fin').value"), self.fmt(833_333))
        self.assertEqual(self.ev("window.App.parse.readAnnual('h-fin', 0)"), 10_000_001)
        self.assertIn("탈락 · 지역가입자 전환 예상", self.render_result())

        # 다시 연간으로 전환 → 표시값과 결과 모두 복원
        self.ctx.eval("__clickUnit('h-fin', 'annual');")
        self.assertEqual(self.ev("window.App.unitOf('h-fin')"), "annual")
        self.assertEqual(self.ctx.eval("document.getElementById('h-fin').value"), self.fmt(10_000_001))
        self.assertEqual(self.ev("window.App.parse.readAnnual('h-fin', 0)"), 10_000_001)
        self.assertIn("탈락 · 지역가입자 전환 예상", self.render_result())

    def test_direct_edit_updates_base(self):
        self.ctx.eval("__clickUnit('h-fin', 'monthly');")
        self.assertEqual(self.ev("window.App.parse.readAnnual('h-fin', 0)"), 10_000_001)
        # 월간 상태에서 사용자가 숫자 입력창을 직접 수정 (833,333 × 12 = 9,999,996)
        self.ctx.eval("__userEdit('h-fin', '833,333');")
        self.assertEqual(self.ev("window.App.parse.readAnnual('h-fin', 0)"), 9_999_996)
        # 연간으로 전환하면 새 월간 값 기준 연간 금액이 표시됨
        self.ctx.eval("__clickUnit('h-fin', 'annual');")
        self.assertEqual(self.ctx.eval("document.getElementById('h-fin').value"), self.fmt(9_999_996))
        self.assertEqual(self.ev("window.App.parse.readAnnual('h-fin', 0)"), 9_999_996)

    def test_direct_edit_in_annual_mode_updates_on_toggle(self):
        self.ctx.eval("__userEdit('h-fin', '10,000,002');")
        self.ctx.eval("__clickUnit('h-fin', 'monthly');")
        self.assertEqual(self.ev("window.App.parse.readAnnual('h-fin', 0)"), 10_000_002)
        self.ctx.eval("__clickUnit('h-fin', 'annual');")
        self.assertEqual(self.ctx.eval("document.getElementById('h-fin').value"), self.fmt(10_000_002))

    def test_all_health_unit_fields_round_trip(self):
        # 같은 로직을 쓰는 공적연금·근로·사업·기타 입력도 원본 보존
        cases = {
            "h-public": (18_000_001, 1_500_000),
            "h-earned": (24_000_001, 2_000_000),
            "h-business": (3_000_001, 250_000),
            "h-other": (1_000_001, 83_333),
        }
        for fid, (annual, monthly_shown) in cases.items():
            with self.subTest(field=fid):
                self.ctx.eval(f"document.getElementById('{fid}').value = '{self.fmt(annual)}';")
                self.ctx.eval(f"document.getElementById('{fid}').dispatchEvent(new Event('input', {{bubbles:true}}));")
                self.ctx.eval(f"__clickUnit('{fid}', 'monthly');")
                self.assertEqual(self.ctx.eval(f"document.getElementById('{fid}').value"), self.fmt(monthly_shown))
                self.assertEqual(self.ev(f"window.App.parse.readAnnual('{fid}', 0)"), annual)
                self.ctx.eval(f"__clickUnit('{fid}', 'annual');")
                self.assertEqual(self.ctx.eval(f"document.getElementById('{fid}').value"), self.fmt(annual))
                self.assertEqual(self.ev(f"window.App.parse.readAnnual('{fid}', 0)"), annual)


if __name__ == "__main__":
    unittest.main()
