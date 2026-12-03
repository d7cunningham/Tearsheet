# 9. Sentiment

Status: replaced in company reports by [note 11](0011-rating-and-target.md). It still describes the test in
[note 10](0010-investibility-score.md).

## Decisions

**Filing tone counts words from the Loughran-McDonald lists** (Loughran and McDonald, 2011). General word
lists misread financial text: "liability", "tax" and "cost" aren't bad news in a 10-K. The lists are
free for research but may not be passed on, so the app downloads them and they aren't in this
repository.

**The direction matters more than the level.** A drug maker always writes more negative words than a
retailer. Reports are therefore shown next to the year before, and quarterly reports next to the
same quarter.

**There are two counts, and they are never mixed.** The authors publish counts for every 10-K since 1993,
which cover the whole filing with its exhibits. The backtest of the score uses these. Reports
and today's scores use counts made here from the main document, because they include this week's
filings. For 23 companies, the two rank negative words alike (correlation 0.86) and uncertainty words
too (0.75). Litigious words agree less (0.51), since contracts in exhibits are full of them, and the
score doesn't use those.

**Consumer sentiment is experimental.** It is hidden until asked for, applies only to companies that sell
to consumers, and is left out of the published score. The backtest shows the score with and without it.

**It uses Wikipedia article views and the University of Michigan survey.** Both are official, free and need no account.
Views stand for attention, which isn't the same as approval. The latest three complete months
are compared with the same months a year earlier, which removes the seasons.

## Sources that were left out

- **Reddit** refuses automated requests without an account, and by most accounts now approves access
  case by case. A tool that others should be able to run can't depend on that.
- **Google Trends** has no official public interface, and the unofficial ways can stop working at any time.
- **News and social media feeds** with any history cost money.

## Known limitations

- Word counts don't understand sentences. "We did not have losses" counts as negative.
- Companies reuse most of their text, so changes are small and partly follow new disclosure rules.
- An article is matched to a company through Wikidata and the list of index members. A renamed article can lose its history.
- The survey is the same for every company. It is context and not part of any score.
