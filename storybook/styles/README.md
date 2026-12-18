# styles/ — 레퍼런스 그림체

사용자가 준 그림체 레퍼런스를 폴더 하나에 모은다. 책의 `book.json` 에 `"style": "<폴더 이름>"` 으로 연결된다.

```
styles/<스타일id>/
  ref1.png, ref2.jpg …   사용자가 준 레퍼런스 그림 (AI 그림 생성 때 참조 이미지로 같이 보냄)
  style.json             Claude 가 그림을 보고 쓴 그림체 분석 (영어 prompt · palette · notes)
```

GitHub 웹에서 이 폴더에 그림을 올려도 된다 (Add file → Upload files). 다음 세션이 `git pull` 하면 바로 쓴다.
style.json 형식은 `storybook/strategy/art.md` 1절.
