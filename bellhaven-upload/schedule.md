# Daily schedule

The daily job is `pipeline.py`. It only queues proposals, so it is safe to run unattended.
Run it on the machine that holds `data/state.db`, because that file stores past decisions.

Mac or Linux (cron, 6:23 every morning):

    23 6 * * * cd /path/to/bellhaven-sync && python3 pipeline.py >> data/daily.log 2>&1

Windows (Task Scheduler, run once in PowerShell from this folder):

    $action  = New-ScheduledTaskAction -Execute "py" -Argument "pipeline.py" -WorkingDirectory "$PWD"
    $trigger = New-ScheduledTaskTrigger -Daily -At 6:23am
    Register-ScheduledTask -TaskName "Bellhaven sync" -Action $action -Trigger $trigger
