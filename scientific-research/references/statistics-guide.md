# Statistics and Uncertainty Estimation Guide

## What the bundled engine computes (pure Python)
- Descriptive stats: mean, sample std (ddof=1), standard error.
- Confidence intervals: Student-t based, with t critical values obtained by
  numerically integrating the t PDF and inverting the CDF (bisection).
- Welch's two-sample t-test with Welch–Satterthwaite df and two-sided p-value.
- Chi-square goodness-of-fit with p-value from the regularized upper
  incomplete gamma (series + continued fraction).
- Least-squares linear regression with R².
- Bootstrap percentile CIs with a fixed seed.

## Reporting rules
- Always report point estimate **and** uncertainty (CI or SE).
- State the test, alpha level, and whether the result is significant.
- With small samples, prefer bootstrap CIs and say so.
- Never report a p-value from a test that was not actually executed.

## Falsification
A hypothesis "the means differ" is falsified when p ≥ alpha; record the
negative result in history as status `falsified` when the criterion demands.
