"""Bridge blocking Ollama generation to a cancellable NDJSON response."""
import asyncio
import json

from fastapi import HTTPException
from fastapi.responses import StreamingResponse

from job_context import JobContext, checkpoint, current_job
import security_audit as audit
import error_tracking


def frame(**fields):
    return json.dumps(fields, ensure_ascii=False) + "\n"


def stream_response(generate, authorized, finish):
    async def events():
        loop = asyncio.get_running_loop()
        queue = asyncio.Queue()
        job = JobContext()

        def worker():
            token = current_job.set(job)
            size = 0

            def publish(text):
                nonlocal size
                checkpoint()
                size += len(text)
                if size > 131072:
                    raise RuntimeError("Response too large")
                loop.call_soon_threadsafe(queue.put_nowait, text)

            try:
                answer = generate(publish)
                checkpoint()
                loop.call_soon_threadsafe(queue.put_nowait, (answer,))
            except Exception as error:
                if not job.cancelled.is_set():
                    error_tracking.capture("stream", error)
                    loop.call_soon_threadsafe(queue.put_nowait, None)
            finally:
                current_job.reset(token)

        task = asyncio.create_task(asyncio.to_thread(worker))
        parts = []
        try:
            while True:
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=0.5)
                except TimeoutError:
                    if authorized():
                        continue
                    item = None
                if not authorized():
                    raise HTTPException(401)
                if item is None:
                    raise HTTPException(503)
                if isinstance(item, str):
                    parts.append(item)
                    yield frame(delta=item)
                    continue

                answer, = item
                prefix = "".join(parts)
                if not answer.startswith(prefix):
                    raise HTTPException(503)
                # Cache hits, retrieval notices and document citations arrive here.
                if len(answer) > len(prefix):
                    yield frame(delta=answer[len(prefix):])
                await asyncio.sleep(0)
                if not authorized():
                    raise HTTPException(401)
                result = await asyncio.to_thread(finish, answer) if finish else {}
                if not authorized():
                    raise HTTPException(401)
                audit.record("api", "success")
                yield frame(done=True, **result)
                return
        except HTTPException as exc:
            audit.record("api", "denied" if exc.status_code == 401 else "failed")
            yield frame(error=exc.status_code)
        except Exception as error:
            error_tracking.capture("stream", error)
            audit.record("api", "failed")
            yield frame(error=503)
        finally:
            job.cancel()
            task.cancel()

    return StreamingResponse(events(), media_type="application/x-ndjson",
                             headers={"X-Accel-Buffering": "no"})
