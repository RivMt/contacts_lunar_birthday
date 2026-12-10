# Google 연락처 음력 생일 갱신

Google 연락처의 맞춤 입력란 `useLunarBirthday` 값이 문자열 `true`인 연락처를 찾습니다. `lunarBirthday`에 생년과 음력 월일을 `YYYY-MM-DD`로 적으면, 한국 표준시 기준 올해의 같은 음력 월일을 양력으로 바꿔 기본 생일 필드에 저장합니다. 변환은 한국천문연구원 기준의 `korean-lunar-calendar`가 담당합니다. [라이브러리 문서](https://pypi.org/project/korean-lunar-calendar/)

| 연락처 맞춤 입력란 | 예시 값 |
| --- | --- |
| `useLunarBirthday` | `true` |
| `lunarBirthday` | `1971-10-28` |

2026년에 실행하면 음력 2026년 10월 28일을 양력 `2026-12-06`으로 저장합니다. 기본 생일 필드의 연도도 계산된 양력 연도로 바뀌며, 태어난 해는 `lunarBirthday`에 보존됩니다. 음력 12월처럼 양력으로 다음 해에 해당하면 그 날짜를 그대로 저장합니다. [한국천문연구원 월별 음양력](https://astro.kasi.re.kr/kor/life/pageView/5)

`YYYY-MM-DD` 형식은 평달로 해석합니다. 그해 음력에 해당 날짜가 없거나 변환 범위를 벗어나면 해당 연락처를 건너뜁니다. 라이브러리의 변환 범위는 음력 `1000-01-01`부터 `2050-11-18`까지입니다. 이미 같은 날짜가 저장된 연락처는 건너뜁니다. [People API 생일 갱신](https://developers.google.com/people/api/rest/v1/people/updateContact)

## Google OAuth 설정

1. Google Cloud 프로젝트에서 [People API](https://console.cloud.google.com/apis/library/people.googleapis.com)를 사용 설정합니다.
2. Google Auth Platform에서 동의 화면을 구성합니다. 외부 앱의 게시 상태가 **테스트**라면 사용할 Google 계정을 테스트 사용자로 추가합니다.
3. 유형이 **데스크톱 앱**인 OAuth 클라이언트를 만들고 JSON 파일을 다운로드합니다. 연락처 갱신에는 사용자 OAuth의 `https://www.googleapis.com/auth/contacts` 권한이 필요합니다. [Google 데스크톱 OAuth 안내](https://developers.google.com/identity/protocols/oauth2/native-app)
4. 프로젝트에 `config/` 디렉터리를 만들고 `config.example.json`을 `config/config.json`으로 복사합니다. 다운로드한 JSON을 `config/client_secret.json`에 저장합니다. 설정에 지정한 상대 경로는 설정 파일이 있는 디렉터리를 기준으로 해석됩니다.

외부 앱의 게시 상태가 **테스트**라면 이 권한의 갱신 토큰은 7일 후 만료됩니다. 6개월간 사용하지 않은 토큰도 만료될 수 있습니다. 만료되거나 권한이 취소되면 `--authorize`를 다시 실행합니다. [Google 갱신 토큰 만료 조건](https://developers.google.com/identity/protocols/oauth2#expiration)

## 로컬 실행

Python 3.10 이상이 필요합니다. `--authorize`를 실행하면 터미널에 Google 승인 링크가 표시됩니다. 같은 컴퓨터의 브라우저에서 링크를 열고 갱신할 연락처가 있는 Google 계정을 선택하면 `config/token.json`이 생성됩니다.

macOS / Linux

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python lunar_birthday.py --authorize
.venv/bin/python lunar_birthday.py --dry-run
.venv/bin/python lunar_birthday.py
```

Windows PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe lunar_birthday.py --authorize
.\.venv\Scripts\python.exe lunar_birthday.py -n
.\.venv\Scripts\python.exe lunar_birthday.py
```

`-n`과 `--dry-run`은 변경 예정 연락처와 기존·계산 날짜를 출력합니다. People API의 연락처 조회만 호출합니다. 다른 설정 파일은 `--config 경로`로 지정할 수 있습니다. 실행 중 잘못된 날짜나 연락처별 갱신 오류가 있으면 해당 연락처를 건너뛰고 종료 코드 `1`을 반환합니다. 동시 수정으로 갱신이 거부되면 다음 실행에서 연락처의 최신 상태를 다시 조회합니다.

## 서버 CLI에서 OAuth 승인

서버에 프로젝트, Python 가상환경과 의존성, `config/config.json`, `config/client_secret.json`을 준비합니다. 브라우저가 있는 컴퓨터에서 로컬 포트 포워딩과 함께 서버에 접속합니다.

```sh
ssh -o ExitOnForwardFailure=yes -L 127.0.0.1:8765:127.0.0.1:8765 user@server
```

SSH 세션에서 프로젝트 디렉터리로 이동해 승인 명령을 실행합니다.

```sh
.venv/bin/python lunar_birthday.py --authorize --oauth-port 8765
```

SSH 터미널에 표시된 링크를 **브라우저가 있는 컴퓨터**에서 엽니다. 승인 후 브라우저가 보내는 루프백 응답은 SSH 터널을 통해 서버에 도착하고, 서버의 `config/token.json`에 토큰이 저장됩니다. 승인할 때까지 SSH 세션을 열어 두세요. 포트가 이미 사용 중이면 SSH 명령의 두 포트와 `--oauth-port`를 같은 값으로 바꿉니다. [Google 루프백 승인 안내](https://developers.google.com/identity/protocols/oauth2/native-app#redirect-uri_loopback) · [OpenSSH 포트 포워딩](https://man.openbsd.org/ssh.1#L)

## Docker

OAuth 승인을 마친 뒤 `config/`를 읽기 전용으로 연결합니다. 인증 파일은 빌드 컨텍스트에서 제외됩니다. 아래 Linux 명령은 호스트에서 토큰을 읽을 수 있는 현재 사용자의 UID와 GID를 컨테이너에 전달합니다. [Docker 바인드 마운트 문서](https://docs.docker.com/engine/storage/bind-mounts/)

```sh
docker build -t contacts-lunar-birthday .
docker run --rm --user "$(id -u):$(id -g)" --mount "type=bind,source=$PWD/config,target=/config,readonly" contacts-lunar-birthday -n
docker run --rm --user "$(id -u):$(id -g)" --mount "type=bind,source=$PWD/config,target=/config,readonly" contacts-lunar-birthday
```

Docker Desktop의 Windows PowerShell에서는 다음과 같이 실행합니다. 확인이 끝나면 마지막 `-n`을 빼고 실행합니다.

```powershell
docker build -t contacts-lunar-birthday .
docker run --rm --mount "type=bind,source=$((Get-Location).Path)\config,target=/config,readonly" contacts-lunar-birthday -n
```

### Docker Compose

프로젝트 루트에서 실행합니다. 먼저 [Google OAuth 설정](#google-oauth-설정)의 `config/config.json`과 `config/client_secret.json`을 준비합니다. Linux에서는 `export CONTAINER_USER="$(id -u):$(id -g)"`로 설정 파일을 읽고 토큰을 저장할 사용자의 UID와 GID를 지정합니다.

```sh
# Authorize once. Open the link printed in the terminal.
docker compose -f examples/docker-compose.yml run --rm -p 127.0.0.1:8765:8765 -v "${PWD}/config:/config" contacts-lunar-birthday authorize

# Preview changes.
docker compose -f examples/docker-compose.yml run --rm contacts-lunar-birthday test

# Update birthdays once.
docker compose -f examples/docker-compose.yml up
```

`authorize`에서만 콜백 포트를 호스트의 루프백에 연결하고 `config/`를 쓰기 가능하게 마운트합니다. 원격 Docker 호스트에서 승인할 때는 [서버 CLI 승인 절차](#서버-cli에서-oauth-승인)의 SSH 포워딩을 함께 사용합니다. `test`와 `up`은 `config/`를 읽기 전용으로 연결합니다. [Docker Compose run](https://docs.docker.com/reference/cli/docker/compose/run/)

Compose 없이도 이미지 이름 뒤에 `authorize` 또는 `test`를 붙일 수 있습니다. `authorize`에서는 `-p 127.0.0.1:8765:8765`와 쓰기 가능한 `/config` 마운트가 필요합니다. 명령을 생략하면 실제 갱신을 실행합니다.

## GitHub Actions

`.github/workflows/docker.yml`은 브랜치 푸시, PR, 수동 실행에서 `linux/amd64` 이미지를 빌드하고 컨테이너의 `--help` 실행을 확인합니다. 기본 브랜치의 푸시와 수동 실행에서는 GitHub Container Registry(GHCR)에 `ghcr.io/<소유자>/<저장소>:latest`와 전체 커밋 SHA 태그를 게시합니다. 게시에는 GitHub가 발급하는 `GITHUB_TOKEN`을 사용합니다. [GitHub 컨테이너 이미지 게시 문서](https://docs.github.com/en/actions/tutorials/publish-packages/publish-docker-images)

## systemd

Docker Engine이 설치된 Linux 서버에서 실행합니다. 로컬에서 OAuth 승인을 마쳤다면 `config/config.json`과 `config/token.json`을 서버로 복사합니다. 서버 CLI에서 승인했다면 서버에 준비한 파일을 사용합니다. 서비스는 설치할 때 지정한 이미지를 한 번 실행하고 종료된 컨테이너를 제거합니다. [systemd 서비스 문서](https://www.freedesktop.org/software/systemd/man/latest/systemd.service.html)

아래의 `owner/repo`를 소문자 GitHub 소유자명과 저장소명으로 바꿉니다. GHCR 패키지가 비공개라면 먼저 `sudo docker login ghcr.io --username GITHUB_USERNAME`을 실행하고, 암호 입력란에 `read:packages` 권한이 있는 GitHub 개인 액세스 토큰(classic)을 입력합니다. 로컬 빌드 이미지를 쓰려면 `image=contacts-lunar-birthday:latest`를 지정하고 `sudo docker pull "$image"` 명령 자리에 `sudo docker build -t "$image" .`를 실행합니다. [GHCR 이미지 다운로드 문서](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry#pulling-container-images)

```sh
image=ghcr.io/owner/repo:latest
sudo docker pull "$image"

if ! id contacts-lunar-birthday >/dev/null 2>&1; then
  sudo useradd --system --user-group --no-create-home --shell /usr/sbin/nologin contacts-lunar-birthday
fi
container_user="$(id -u contacts-lunar-birthday):$(id -g contacts-lunar-birthday)"
sudo install -d -m 0750 -g contacts-lunar-birthday /etc/contacts-lunar-birthday
sudo install -m 0640 -g contacts-lunar-birthday config/config.json config/token.json /etc/contacts-lunar-birthday/
printf 'IMAGE=%s\nCONTAINER_USER=%s\n' "$image" "$container_user" |
  sudo tee /etc/contacts-lunar-birthday/docker.env >/dev/null
sudo install -m 0644 systemd/contacts-lunar-birthday.service /etc/systemd/system/
sudo systemctl daemon-reload

sudo docker run --rm --init --pull=never --user "$container_user" \
  --mount type=bind,source=/etc/contacts-lunar-birthday,target=/config,readonly "$image" -n
sudo systemctl start contacts-lunar-birthday.service
sudo journalctl -u contacts-lunar-birthday.service -n 30
```

서비스는 서버에 저장된 이미지를 사용합니다. 새 `latest`를 적용하려면 서버에서 같은 이미지 이름으로 `sudo docker pull "$image"`를 다시 실행한 뒤 서비스를 시작합니다. 특정 버전을 고정하려면 `docker.env`의 `IMAGE`에 게시된 커밋 SHA 태그를 지정합니다.
