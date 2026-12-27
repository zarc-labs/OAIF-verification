# OAIF 5.0.0 candidate evidence

[Source revision](https://github.com/zarc-labs/OAIF/tree/f449a24253748631d7f4e4328a13a9897238bc16) · [Main verification](https://github.com/zarc-labs/OAIF/actions/runs/52133764611) · [Actions bundle](https://github.com/zarc-labs/OAIF/actions/runs/52133764611/artifacts/17985986688)

The inventory and verification log are the outputs of the exact main push. SHA256SUMS also covers the source archive in the Actions bundle. To reconstruct that archive from an OAIF Git checkout with the same Git and gzip versions, run

```sh
git archive --format=tar --prefix=OAIF-5.0.0/ f449a24253748631d7f4e4328a13a9897238bc16 | gzip -n > OAIF-5.0.0.tar.gz
sha256sum --check SHA256SUMS
```

This record preserves technical evidence only. Independent review, rights clearance, manual decisions and final owner authorization remain separate. Follow [the decision procedure](https://github.com/zarc-labs/OAIF/blob/f449a24253748631d7f4e4328a13a9897238bc16/governance/verification.md) for this revision.
