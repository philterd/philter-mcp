# Releasing

A release is a git tag, a Docker image, and a GitHub release that share one plain version
number, such as `0.2.0`. A version number is never reused.

Images are built and pushed by hand, from a machine that holds the Docker Hub credential.
CI builds the image to test it, but no workflow publishes one.

The examples use `0.2.0`. Replace it with the version you are releasing.

## 1. Prepare the release commit

1. Set the version in `pyproject.toml` and `src/philter_mcp/__init__.py`.
2. Update the README and `docs/docs/` for any changed behavior, including the supported
   Philter version.
3. Run the tests with `pytest`.
4. Commit, push `main`, and wait for CI to pass:

   ```bash
   git push origin main
   ```

## 2. Build and test the image

Build from the release commit with no uncommitted changes. Building the arm64 image on an
amd64 machine, or the reverse, needs QEMU emulation.

```bash
git status --short    # prints nothing
./build-image.sh 0.2.0
```

This creates `philterd/philter-mcp:0.2.0-amd64` and `philterd/philter-mcp:0.2.0-arm64`
locally. Run the one for your machine against a supported Philter version, using the
README's client configuration with that image tag. Check that `status`, `redact_text`, and
`list_policies` work. `status` does not use the API key, so it is not enough by itself.

## 3. Tag the commit

```bash
git tag -s 0.2.0 -m "0.2.0"
git push origin 0.2.0
```

## 4. Push the image

```bash
./push-image.sh 0.2.0
```

Pull `philterd/philter-mcp:0.2.0` and repeat the check from step 2. Then point `latest` at
the same image:

```bash
docker buildx imagetools create -t philterd/philter-mcp:latest philterd/philter-mcp:0.2.0
```

Both tags should show the same digest, for `linux/amd64` and `linux/arm64`:

```bash
docker buildx imagetools inspect philterd/philter-mcp:0.2.0
docker buildx imagetools inspect philterd/philter-mcp:latest
```

## 5. Create the GitHub release

Write release notes that cover what changed, what to change when upgrading, and which
Philter versions are supported. Then create the release from the tag:

```bash
gh release create 0.2.0 --verify-tag --title "Philter MCP 0.2.0" --notes-file notes.md
```

## PyPI

The package is not on PyPI yet. See
[#4](https://github.com/philterd/philter-mcp/issues/4).
