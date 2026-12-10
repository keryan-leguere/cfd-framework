C----------------------------------------------------------------------
C     AERO_PROBE.INC -- sondes de validation (COMMON /PROBE/ et
C                       COMMON /PRBDSP/)
C
C     Apres chaque lecture de table, AERCAL recopie la valeur
C     interpolee dans VALID_TAB_<TABLE>, avant toute autre operation
C     (increment propulsif, gouvernes, report des moments). Le test de
C     lecture de table (cfd-validation) les lit apres chaque appel via
C     f2py : lib.probe.valid_tab_cx, ...
C
C     Une sonde que l'appel n'a pas atteinte garde sa valeur
C     precedente : l'appelant la remet a zero ou a NaN avant l'appel
C     (VALID_TAB_DCXP n'est ecrite que si IPROPU = 1).
C
C     COMMON /PRBDSP/ : autour de la dispersion (AERDSP), pour chaque
C     table dispersee, VALID_DSP_<TABLE>_NOM = la valeur nominale juste
C     avant la dispersion, puis VALID_DSP_<TABLE> = B + F * nominale,
C     celle qui entre dans la reconstruction des coefficients. Ici la
C     nominale est la valeur lue (VALID_TAB_<TABLE>) ; dans un autre
C     code, un calcul peut s'intercaler entre table et dispersion :
C     c'est la nominale que le test de dispersion prend pour reference.
C----------------------------------------------------------------------
      DOUBLE PRECISION VALID_TAB_CX, VALID_TAB_CZ, VALID_TAB_CM
      DOUBLE PRECISION VALID_TAB_CY, VALID_TAB_CL, VALID_TAB_CN
      DOUBLE PRECISION VALID_TAB_DCXP, VALID_TAB_DCMG
      DOUBLE PRECISION VALID_TAB_DCZR, VALID_TAB_DCXB
      DOUBLE PRECISION VALID_TAB_CLP, VALID_TAB_CMQ, VALID_TAB_CMAP
      DOUBLE PRECISION VALID_TAB_CNR, VALID_TAB_CNBP
      COMMON /PROBE/ VALID_TAB_CX, VALID_TAB_CZ, VALID_TAB_CM,
     &               VALID_TAB_CY, VALID_TAB_CL, VALID_TAB_CN,
     &               VALID_TAB_DCXP, VALID_TAB_DCMG,
     &               VALID_TAB_DCZR, VALID_TAB_DCXB,
     &               VALID_TAB_CLP, VALID_TAB_CMQ, VALID_TAB_CMAP,
     &               VALID_TAB_CNR, VALID_TAB_CNBP
      DOUBLE PRECISION VALID_DSP_CX_NOM, VALID_DSP_CX
      DOUBLE PRECISION VALID_DSP_CZ_NOM, VALID_DSP_CZ
      DOUBLE PRECISION VALID_DSP_CM_NOM, VALID_DSP_CM
      DOUBLE PRECISION VALID_DSP_CY_NOM, VALID_DSP_CY
      DOUBLE PRECISION VALID_DSP_CL_NOM, VALID_DSP_CL
      DOUBLE PRECISION VALID_DSP_CN_NOM, VALID_DSP_CN
      DOUBLE PRECISION VALID_DSP_DCXP_NOM, VALID_DSP_DCXP
      DOUBLE PRECISION VALID_DSP_DCMG_NOM, VALID_DSP_DCMG
      COMMON /PRBDSP/ VALID_DSP_CX_NOM, VALID_DSP_CX,
     &                VALID_DSP_CZ_NOM, VALID_DSP_CZ,
     &                VALID_DSP_CM_NOM, VALID_DSP_CM,
     &                VALID_DSP_CY_NOM, VALID_DSP_CY,
     &                VALID_DSP_CL_NOM, VALID_DSP_CL,
     &                VALID_DSP_CN_NOM, VALID_DSP_CN,
     &                VALID_DSP_DCXP_NOM, VALID_DSP_DCXP,
     &                VALID_DSP_DCMG_NOM, VALID_DSP_DCMG
