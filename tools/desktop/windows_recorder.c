/* Stream the default Windows microphone as 16 kHz, mono, signed 16-bit PCM. */
#include <windows.h>
#include <mmsystem.h>
#include <fcntl.h>
#include <io.h>
#include <stdio.h>

#define RATE 16000
#define BUFFERS 4
#define CHUNK_BYTES (RATE * 2 / 25)

int main(void)
{
    WAVEFORMATEX format = {WAVE_FORMAT_PCM, 1, RATE, RATE * 2, 2, 16, 0};
    char audio[BUFFERS][CHUNK_BYTES];
    WAVEHDR buffers[BUFFERS] = {0};
    HWAVEIN input = NULL;
    HANDLE ready = CreateEventW(NULL, FALSE, FALSE, NULL);
    if (!ready) {
        fputs("Could not initialise microphone capture.\n", stderr);
        return 1;
    }

    _setmode(_fileno(stdout), _O_BINARY);
    MMRESULT result = waveInOpen(&input, WAVE_MAPPER, &format, (DWORD_PTR)ready, 0, CALLBACK_EVENT);
    unsigned prepared = 0;
    if (result == MMSYSERR_NOERROR) {
        for (unsigned i = 0; i < BUFFERS; ++i) {
            buffers[i].lpData = audio[i];
            buffers[i].dwBufferLength = CHUNK_BYTES;
            result = waveInPrepareHeader(input, &buffers[i], sizeof(buffers[i]));
            if (result != MMSYSERR_NOERROR)
                break;
            ++prepared;
            result = waveInAddBuffer(input, &buffers[i], sizeof(buffers[i]));
            if (result != MMSYSERR_NOERROR)
                break;
        }
    }
    if (result == MMSYSERR_NOERROR)
        result = waveInStart(input);

    unsigned next = 0;
    while (result == MMSYSERR_NOERROR) {
        DWORD wait = WaitForSingleObject(ready, 5000);
        if (wait != WAIT_OBJECT_0) {
            fputs("The microphone did not deliver audio. Check its connection and permissions.\n", stderr);
            result = MMSYSERR_ERROR;
            break;
        }
        while (buffers[next].dwFlags & WHDR_DONE) {
            WAVEHDR *finished = &buffers[next];
            DWORD size = finished->dwBytesRecorded;
            if (fwrite(finished->lpData, 1, size, stdout) != size || fflush(stdout) == EOF)
                goto cleanup;
            result = waveInAddBuffer(input, finished, sizeof(*finished));
            if (result != MMSYSERR_NOERROR)
                break;
            next = (next + 1) % BUFFERS;
        }
    }

cleanup:
    if (input) {
        waveInReset(input);
        for (unsigned i = 0; i < prepared; ++i)
            waveInUnprepareHeader(input, &buffers[i], sizeof(buffers[i]));
        waveInClose(input);
    }
    CloseHandle(ready);
    if (result != MMSYSERR_NOERROR) {
        fprintf(stderr, "Windows microphone error %u. Check the default input device and permissions.\n", result);
        return 1;
    }
    return 0;
}
