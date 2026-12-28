# Active jobs in Meshwake

The companion serves a read-only list of running jobs at `GET /api/jobs`. It requires the same Tailscale identity or API access as the fleet dashboard. Anyone allowed to use the dashboard can see job titles and device labels. Use neutral names and keep prompts, logs, credentials, file paths and command lines out of them.

Choose either source or enable both. Restart the companion after changing its `.env`. With both sources off, the native app hides Active jobs. Demo mode uses two simulated jobs and never reads the configured files.

## Blender renders

Set `BLENDER_RENDER_DIR` to the folder receiving the current animation’s frames, `BLENDER_TOTAL_FRAMES` to the planned frame count and `NODEHQ_DEVICE_LABEL` to a short display name. For example, a render that will produce 240 frames might use these settings.

```dotenv
BLENDER_RENDER_DIR=/Users/example/Renders/current
BLENDER_TOTAL_FRAMES=240
NODEHQ_DEVICE_LABEL=Studio
```

The existing frame monitor counts PNG and EXR files in the directory tree. Use a clean directory for each render. A job appears after the first frame and disappears when the target count is reached or no new frame has appeared for ten minutes. Progress is inferred from frame files, so a long frame can temporarily hide the job. The mobile feed shows frame counts and omits the directory name and log.

## Coding agents and other reported jobs

Set `NODEHQ_JOBS_FILE` to the absolute path of a private JSON file on the companion host. Choose a directory outside `FILE_BROWSER_ROOT`. Use a regular file with a single link and a plain filename ending in `.json`. Only the account running the companion and the reporting tool should have access.

```dotenv
NODEHQ_JOBS_FILE=/Users/example/Library/Application Support/Meshwake/jobs.json
NODEHQ_DEVICE_LABEL=Studio
```

Have a local automation or job runner replace the file atomically with the active list at least once a minute. Use one writer or coordinate writes across reporters. Remove the entry when the job finishes. The companion reads this file and never scans processes or runs commands from it.

Replace the example timestamps with the current Unix time in seconds on each update.

```json
{
  "jobs": [
    {
      "id": "unit-tests",
      "kind": "agent",
      "title": "Running unit tests",
      "device": "Studio",
      "updated_at": 1781234567
    },
    {
      "id": "turntable",
      "kind": "blender",
      "title": "Turntable render",
      "device": "Render PC",
      "progress": 0.45,
      "updated_at": 1781234567
    }
  ]
}
```

| Field | Requirements |
| --- | --- |
| `id` | Stable identifier of 1–64 ASCII letters, digits, underscores or hyphens. The newest entry wins for duplicates. |
| `kind` | `agent` or `blender`. |
| `title` | 1–96 printable characters. |
| `device` | Optional display label of 1–64 printable characters. Defaults to `NODEHQ_DEVICE_LABEL`, which defaults to `Host`. |
| `progress` | Optional fraction from 0 to 1. Omit or use `null` for an indeterminate task. |
| `updated_at` | Unix seconds, including optional fractions. The companion ignores records older than 120 seconds or more than 30 seconds ahead of its clock. |

The UTF-8 file limit is 64 KiB and 64 records. Missing, invalid or oversized files contribute no jobs. Invalid records are ignored individually. A progress value of 1 stays visible until the record is removed or expires.

The response contains `enabled` and `jobs`. The companion prefixes reported identifiers with `reported-` to keep them separate from the built-in `blender-monitor`. It sends only the six fields above. The built-in monitor uses the time of the latest check for `updated_at`. To avoid duplicates, report a render through only one source.

### Use a local job hook

On a Mac or Linux host with the companion installed, run these commands in the directory containing your companion's `.env`. Call the first command on start and on each progress update, at least once per minute. Call the last command on success, failure or cancellation. Each ID tracks one job.

```sh
python -m nodehq.job tests --title "Running tests"
python -m nodehq.job tests --title "Running tests" --progress 0.5
python -m nodehq.job tests --finish
```

Use a dedicated file for this helper. It preserves other active jobs, locks concurrent writes and removes expired entries. The dashboard receives only the labels and progress you supply. Automated hooks are optional.
