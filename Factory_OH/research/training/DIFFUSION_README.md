# SO-101 Diffusion Policy 연구용 학습 코드

- so101_diffusion_pick_80k_kaggle.ipynb: 집기 및 들어올리기
- so101_diffusion_place_80k_kaggle.ipynb: 내려놓기 및 원래 자세 복귀
- 원본 시연 168개, 목표 80,000 steps per policy, Kaggle GPU T4 x2.
- 전방/손목 카메라 및 관절 상태를 사용하여 동작 시퀀스를 학습한다.
- 이 노트북은 학습 코드이며 학습 완료 모델 가중치는 포함하지 않는다.
- 학습 결과 추론용 so101_pick_best.zip 및 so101_place_best.zip은 별도 산출물이다.
- 실물 배포본은 IK를 사용한다. 이 연구 코드는 실물 런타임과 분리 보관하며 자동 실행하지 않는다.
