# Test on every pull request

The command line runs a whole test in one process. It needs no database and no server.

```
toughcrowd run --config toughcrowd.yaml
```

It ends with exit code 1 when the result misses your limits, so a build fails on its own.

## GitHub Actions

Copy [`toughcrowd.example.yaml`](../../toughcrowd.example.yaml) into your project as `toughcrowd.yaml`, then add:

```
- uses: actions/checkout@v5
- uses: gourav221b/toughcrowd@main
  env:
    GROQ_API_KEY: ${{ secrets.GROQ_API_KEY }}
```

Pin a release or a commit instead of `main` once there is one. The report appears on the workflow's summary page.

GitHub does not give secrets to pull requests from forks. Those runs will report that nothing was tested, and fail.

## When does it pass?

```
pass_when:
  high_severity_failures: 0
  completed_rate: 0.9
```

`completed_rate` is the share of conversations that reached a verdict. It matters: if your key is wrong or a limit is reached, nothing is tested, and that must not look like success.

## Try it without a key

```
toughcrowd demo support
```

This runs the scripted demo and ends with exit code 1, because the sample bot has planted faults.
