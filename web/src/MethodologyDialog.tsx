import type { ReactNode } from 'react'
import Panel from './Panel'
import { useI18n } from './i18n'

function Block({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="mt-8">
      <h2 className="mb-2 text-[17px] font-semibold">{title}</h2>
      <div className="space-y-3 leading-relaxed">{children}</div>
    </section>
  )
}

// A weight, tier or test beside what it stands for.
function Terms({ rows }: { rows: [ReactNode, ReactNode][] }) {
  return (
    <dl className="border-t border-line">
      {rows.map(([term, meaning], i) => (
        <div key={i} className="grid grid-cols-[8.5rem_1fr] gap-3 border-b border-line py-2 text-[14px]">
          <dt className="font-medium">{term}</dt>
          <dd className="text-muted">{meaning}</dd>
        </div>
      ))}
    </dl>
  )
}

function BodyEn() {
  return (
    <>
      <p className="leading-relaxed">
        Four separate screens run over one list of stocks: the S&amp;P 500, Dow 30 and Nasdaq 100, the 100 largest holdings of the Vanguard Growth, Value and Dividend ETFs (VUG, VTV, VIG), and every other US stock in
        VTI worth $1 billion or more. Each screen asks a different question and they often disagree. The list opens on the stocks that pass all four.
      </p>

      <Block title="Reading the list">
        <p>
          Each tile is one screen. Bright green is a top grade (S or S+, Strong Buy, Deep Buy, every check passed), dark green a pass, grey not a pass, and a dash means it couldn’t judge. Azqato shows its tier, Wealthmatica the checks passed, and Lynch and Graham how far their fair value sits above or below today’s price.
        </p>
        <p>
          The line below marks today’s price in white, with a dot for each fair-price estimate: green above today, red below. “Fair” is their median. “Since” is the first run in which the stock passed exactly the number of screens it passes now, with the price move from then. Sorting by another figure shows that figure there instead. Later picks never replace the first. Picks began with the first four-screen run in October 2026; those from the older three-screen version aren’t carried over.
        </p>
        <p>Open a stock and tap a tile for its working, or type its ticker and press Enter. The 52-week range runs from the year’s low (0) to its high (100). RSI under 30 is oversold and over 70 overbought; the grey band is what lies between. The app checks for new data in the background, and works offline once installed. A dash means the figure is missing. It is never shown as zero.</p>
      </Block>

      <Block title="Azqato">
        <p>Ranks each stock against every other screened stock on six measures, for a score out of 100. It follows the live azqato screener.</p>
        <Terms
          rows={[
            ['Trailing, 25', 'Revenue growth 10, EPS growth 15'],
            ['Forward, 25', 'Revenue growth 10, EPS growth 15, from analysts’ estimates for this fiscal year'],
            ['Valuation, 25', 'Forward PEG'],
            ['Balance sheet, 25', 'Cash to debt'],
          ]}
        />
        <p>The top 22% on a measure earns full marks and the bottom 22% earns none. A missing figure scores zero, and a company losing money ranks last on valuation.</p>
        <Terms
          rows={[
            ['S', 'Top 10%. A perfect 100 is S+'],
            ['A', 'Next 10%'],
            ['B', '20% to 50%'],
            ['C', '50% to 75%'],
            ['F', 'Bottom 25%'],
          ]}
        />
        <p>A or better passes. Because this is a ranking, the same stock can land in a different tier within a single list, such as the S&amp;P 500, so its page lists those too.</p>
      </Block>

      <Block title="Lynch">
        <p>
          Peter Lynch’s growth at a reasonable price. Fair value is earnings &times; (growth + dividend yield), and the grade compares the price with it: Strong Buy, Buy, Hold or Avoid. Strong Buy and Buy
          pass. The discount is measured from a buy price set below fair value, so it can be negative on a Buy. A second grade uses PEG alone, and doesn’t decide the pass.
        </p>
      </Block>

      <Block title="Graham">
        <p>
          Benjamin Graham’s revised formula: earnings &times; (8.5 + 2 &times; growth), adjusted for the current AAA corporate bond yield. The grade is the margin of safety: Deep Buy, Buy, Watch or Avoid. Deep Buy and Buy
          pass.
        </p>
        <p>
          Alongside it are his eight defensive checks, graded Pass, Borderline or Fail, which don’t decide whether the stock passes: company size, a current ratio of at least 2, long-term debt no more than working capital, 10 straight years of positive EPS, 20 years of
          unbroken dividends, 33% EPS growth over 10 years, P/E of 15 or less, and P/B of 1.5 or less. Few stocks clear them, partly because free data rarely goes back 10 years.
        </p>
      </Block>

      <Block title="Wealthmatica">
        <p>The checklist the Wealthmatica newsletter applies in its stock reports, run on the last two to three annual statements.</p>
        <Terms
          rows={[
            ['Revenue', 'Growing 15% or more'],
            ['Growth rate', 'Speeding up, or already 25% or more'],
            ['Free cash flow', 'Positive'],
            ['After stock pay', 'Free cash flow still positive'],
            ['Gross margin', 'Down no more than 1 point'],
            ['Operating margin', 'Up'],
            ['EPS', 'Rising, or a loss narrowing'],
          ]}
        />
        <p>
          Six of seven passes. A check that can’t apply, such as gross margin at a bank, is skipped and the bar moves to 5 of 6 or 4 of 5. With fewer than five checks there is no verdict. The newsletter doesn’t publish
          cut-offs, so these are ours. It also doesn’t penalise a rising share count or debt, so neither do we.
        </p>
      </Block>

      <Block title="Fair price">
        <p>
          Four estimates on one scale: Lynch, Graham, a discounted cash-flow model, and the analysts’ median 12-month target. They often differ by two times or more, so all four are shown, under their median once at least three have a value. The percentage is how far each sits above or below today’s price, which is not the same figure as a discount to fair value.
        </p>
      </Block>

      <Block title="Overall">
        <p>A score out of 100 that doesn’t count toward the four screens.</p>
        <Terms
          rows={[
            ['Value, 35%', 'Lynch, Graham and DCF discounts; cash-flow, earnings and shareholder yield; distance from the 52-week and 5-year lows'],
            ['Quality, 30%', 'Graham’s defensive checks, debt to equity, current ratio, ROIC'],
            ['Growth, 20%', 'Growth rate and how steady it has been'],
            ['Safety, 15%', 'Piotroski F, Altman Z″, debt and liquidity'],
          ]}
        />
        <p>
          The same discount scores less when AAA bond yields are high. Financial companies skip the DCF and earnings-yield parts, and real estate skips the DCF, because those formulas don’t suit them. A missing Piotroski or Altman score counts as a neutral 50, and financial companies have no Altman score. A stock Lynch and Graham can’t value for lack of earnings or growth scores zero on those discounts. Anything else missing is left out of the average.
        </p>
      </Block>

      <Block title="Analyst score">
        <p>A score out of 100 from the Wall Street firms covering the stock. It doesn’t count toward the four screens, and needs at least three firms.</p>
        <Terms
          rows={[
            ['Rating, 40%', 'Strong Buy scores 100; Hold or worse scores 0, because firms rarely say Sell'],
            ['Target, 40%', 'The median 12-month target; 40% or more above today’s price scores 100, at or below it 0'],
            ['Agreement, 20%', 'How close the highest and lowest targets are'],
          ]}
        />
        <p>The weights are ours. Every firm counts the same. The page shows the median and the average target; the median is the one scored, because a single extreme target can’t move it.</p>
      </Block>

      <Block title="SA-style rating">
        <p>
          Our estimate of Seeking Alpha’s Quant Rating from free data. It is not their rating, and it doesn’t count toward the four screens. Each stock gets five grades, A+ to F, against others in its sector. Momentum weighs
          most. Seeking Alpha doesn’t publish its weights or grade bands, so those are ours.
        </p>
        <Terms
          rows={[
            ['Value', 'Forward P/E, PEG, P/B, P/S, price to cash flow, EV to EBIT, EBITDA and sales, dividend yield'],
            ['Growth', 'Revenue and EPS, trailing and forward; EBITDA, operating and free cash flow'],
            ['Profitability', 'Margins, ROE, ROA, ROIC, asset turnover'],
            ['Momentum', 'Price change over 3, 6, 9 and 12 months'],
            ['EPS revisions', '90-day change in the consensus, and upgrades minus downgrades'],
          ]}
        />
        <p>
          As at Seeking Alpha, a stock without analyst coverage isn’t rated and one very weak grade holds the rating at Hold. The spread follows theirs: about 9.5% Strong Buy, 10% Buy, 64% Hold, 8% Sell and 8% Strong Sell.
        </p>
        <p>
          The Alpha Picks emulator applies their published rules to that rating. It buys two stocks a month, from the 1st and the 15th. Each must have been Strong Buy for 75 business days, cost over $10, be worth over $500
          million and not be a REIT. It sells on a Sell rating or after more than 180 days at Hold. Results are compared with the same dollars in SPY, on price alone, while Seeking Alpha also reinvests dividends. Nothing is
          backfilled.
        </p>
      </Block>

      <p className="mt-10 border-t border-line pt-4 text-[13px] text-muted">
        Fundamentals from Yahoo Finance and Finnhub, bond yields from FRED. For education only, not financial advice. Check every stock yourself before acting.
      </p>
    </>
  )
}

function BodyZh() {
  return (
    <>
      <p className="leading-relaxed">
        四項獨立的篩選套用於同一份股票清單：S&amp;P 500、Dow 30、Nasdaq 100，Vanguard 成長、價值與股息 ETF（VUG、VTV、VIG）各自的前 100 大持股，以及 VTI 中其餘市值 10 億美元以上的美股。每項篩選回答不同的問題，結果經常不一致。清單預設顯示四項全數通過的股票。
      </p>

      <Block title="如何閱讀清單">
        <p>每個方塊代表一項篩選：亮綠為最佳評等（S 或 S+、強力買進、深度買進、檢查全數通過），深綠為通過，灰色為未通過，破折號為無法判斷。Azqato 顯示等級，Wealthmatica 顯示通過項數，Lynch 與 Graham 顯示合理價值高於或低於目前股價的幅度。</p>
        <p>下方線條以白線標示目前股價，每個圓點為一種合理價估計，綠色高於股價，紅色低於股價；「合理價」為其中位數。「至今」的日期是該股第一次恰好通過目前這個項數的日期，後面是其後漲跌；依其他數字排序時，該處改為顯示那個數字。之後的入選不會取代最早的紀錄。紀錄從 2026 年 10 月第一次四項篩選開始，先前三項篩選版本的紀錄不予沿用。</p>
        <p>點選股票後再點方塊，可查看該項分數的計算依據；也可輸入代號後按 Enter 直接開啟。52 週區間以一年低點為 0、高點為 100。RSI 低於 30 為超賣，高於 70 為超買，灰色區段為兩者之間。App 會在背景檢查新資料，安裝後可離線使用。破折號代表缺少數值，絕不會顯示為零。</p>
      </Block>

      <Block title="Azqato">
        <p>以六項指標將每檔股票與所有受篩股票相比，滿分 100 分，方法與 azqato 篩選器相同。</p>
        <Terms
          rows={[
            ['近四季，25', '營收成長 10、EPS 成長 15'],
            ['預估，25', '營收成長 10、EPS 成長 15，採分析師對本會計年度的預估'],
            ['估值，25', '預估 PEG'],
            ['資產負債表，25', '現金對債務'],
          ]}
        />
        <p>單項指標前 22% 得滿分，後 22% 得零分。缺少資料以零分計，虧損公司在估值項排名墊底。</p>
        <Terms
          rows={[
            ['S', '前 10%，滿分 100 為 S+'],
            ['A', '次 10%'],
            ['B', '20% 至 50%'],
            ['C', '50% 至 75%'],
            ['F', '後 25%'],
          ]}
        />
        <p>A 以上即通過。由於這是相對排名，同一檔股票在單一清單（例如 S&amp;P 500）內可能落在不同等級，因此個股頁面也會列出。</p>
      </Block>

      <Block title="Lynch">
        <p>Peter Lynch 的合理價格成長法。合理價值為盈餘 &times;（成長率 + 殖利率），並比較股價與合理價值，評為強力買進、買進、持有或避開，前兩者通過。折價是相對於低於合理價值的買進價計算，因此評為買進時也可能是負數。另有只看 PEG 的第二個評等，不影響是否通過。</p>
      </Block>

      <Block title="Graham">
        <p>Benjamin Graham 修訂後的公式：盈餘 &times;（8.5 + 2 &times; 成長率），並依當前 AAA 公司債殖利率調整。依安全邊際評為深度買進、買進、觀察或避開，前兩者通過。</p>
        <p>
          另列出他的八項防禦性檢查，評為通過、臨界或未通過，但不影響此篩選的結果：公司規模、流動比率至少 2、長期債務不超過營運資金、連續 10 年 EPS 為正、連續 20 年配息、10 年 EPS 成長 33%、本益比 15 以下、股價淨值比 1.5
          以下。能通過的股票不多，部分原因是免費資料很少涵蓋 10 年。
        </p>
      </Block>

      <Block title="Wealthmatica">
        <p>Wealthmatica 電子報在個股報告中使用的檢查表，以最近兩到三年的年度財報計算。</p>
        <Terms
          rows={[
            ['營收', '成長 15% 以上'],
            ['成長率', '加速，或已達 25% 以上'],
            ['自由現金流', '為正'],
            ['扣除股票酬勞後', '自由現金流仍為正'],
            ['毛利率', '下降不超過 1 個百分點'],
            ['營業利益率', '上升'],
            ['EPS', '上升，或虧損收斂'],
          ]}
        />
        <p>七項通過六項即通過。無法適用的檢查會略過，例如銀行沒有毛利率，門檻則改為 6 項中 5 項或 5 項中 4 項；適用不足五項則不做判定。電子報未公布門檻，以上數值由我們自訂。電子報不因股數增加或舉債而扣分，我們也不扣。</p>
      </Block>

      <Block title="合理價">
        <p>四種估計畫在同一刻度上：Lynch、Graham、現金流折現模型（DCF），以及分析師 12 個月目標價中位數。彼此常相差兩倍以上，因此四者全部列出；至少三種有數值時，上方另列中位數。百分比是各估計值高於或低於目前股價的幅度，與「相對合理價值折價」不是同一個數字。</p>
      </Block>

      <Block title="綜合">
        <p>滿分 100 分，不計入四項篩選。</p>
        <Terms
          rows={[
            ['價值，35%', 'Lynch、Graham 與 DCF 折價；現金流、盈餘與股東收益率；與 52 週及 5 年低點的距離'],
            ['品質，30%', 'Graham 防禦性檢查、負債權益比、流動比率、ROIC'],
            ['成長，20%', '成長率及其穩定度'],
            ['安全，15%', 'Piotroski F、Altman Z″、負債與流動性'],
          ]}
        />
        <p>AAA 債券殖利率越高，同樣的折價得分越低。金融股略過 DCF 與盈餘殖利率，不動產股略過 DCF，因為這些公式並不適用。缺少 Piotroski 或 Altman 分數時以中性的 50 分計，金融股一律沒有 Altman 分數。因缺少盈餘或成長而無法由 Lynch 與 Graham 估值的股票，該兩項折價以零分計。其他缺少的項目不列入平均。</p>
      </Block>

      <Block title="分析師分數">
        <p>由追蹤該股的華爾街機構得出，滿分 100 分，不計入四項篩選，且至少需要三家機構。</p>
        <Terms
          rows={[
            ['評級，40%', '強力買進為 100 分；持有或更差為 0 分，因為機構很少給出賣出'],
            ['目標價，40%', '12 個月目標價中位數；高於目前股價 40% 以上為 100 分，等於或低於股價為 0 分'],
            ['一致度，20%', '最高與最低目標價的接近程度'],
          ]}
        />
        <p>權重由我們自訂，每家機構份量相同。個股頁面列出目標價的中位數與平均值；計分採用中位數，因為單一極端目標價影響不了它。</p>
      </Block>

      <Block title="SA 風格評級">
        <p>以免費資料估計 Seeking Alpha 的量化評級。這不是其官方評級，也不計入四項篩選。每檔股票與同產業個股相比，得出 A+ 至 F 五項評等，其中動能權重最高。Seeking Alpha 未公開權重與評等級距，因此由我們自訂。</p>
        <Terms
          rows={[
            ['價值', '預估本益比、PEG、股價淨值比、股價營收比、股價現金流比、EV 對 EBIT、EBITDA 與營收、殖利率'],
            ['成長', '過去與預估的營收及 EPS；EBITDA、營業與自由現金流'],
            ['獲利能力', '各項利潤率、ROE、ROA、ROIC、資產周轉率'],
            ['動能', '3、6、9 與 12 個月股價變化'],
            ['EPS 預估修正', '共識預估 90 天變化，以及淨上修次數'],
          ]}
        />
        <p>與 Seeking Alpha 相同，無分析師覆蓋的股票不評級，一項過弱的評等會使評級最高只到持有。分布比例也比照其實際情況：約 9.5% 強力買進、10% 買進、64% 持有、8% 賣出、8% 強力賣出。</p>
        <p>
          Alpha Picks 模擬組合將其公開規則套用於此評級：每月自 1 日與 15 日起各買進一檔，個股須連續 75 個營業日為強力買進、股價高於 10 美元、市值高於 5 億美元且不是 REIT；評級轉為賣出或持有超過 180
          天即賣出。結果與同額投入 SPY 比較，僅計股價，而 Seeking Alpha 另計入股息再投資。不回溯補資料。
        </p>
      </Block>

      <p className="mt-10 border-t border-line pt-4 text-[13px] text-muted">基本面資料來自 Yahoo Finance 與 Finnhub，債券殖利率來自 FRED。僅供教育用途，並非投資建議。採取任何行動前，請自行查證每一檔股票。</p>
    </>
  )
}

export default function MethodologyDialog({ onClose }: { onClose: () => void }) {
  const { m, lang } = useI18n()
  return (
    <Panel label={m.methodologyTitle} onClose={onClose}>
      <h1 className="mb-3 text-[26px] font-semibold leading-tight">{m.methodologyTitle}</h1>
      {lang === 'zh-TW' ? <BodyZh /> : <BodyEn />}
    </Panel>
  )
}
